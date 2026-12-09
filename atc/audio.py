"""Audio I/O: driver (host API) + device selection, multichannel streams, ring buffer, signal sources.

Real hardware goes through PortAudio (python-sounddevice). On Windows the ASIO-enabled PortAudio DLL that
ships with sounddevice is selected with SD_ENABLE_ASIO before the import.
"""
from __future__ import annotations

import os
import sys
import threading
from dataclasses import dataclass

import numpy as np


if sys.platform == "win32":
    os.environ.setdefault("SD_ENABLE_ASIO", "1")

try:
    import sounddevice as sd   # noqa: E402
    SD_ERROR = ""
except Exception as e:  # noqa: BLE001 — PortAudio missing etc.
    sd = None
    SD_ERROR = str(e)

DEMO_API = "Demo (simulated tape machine)"
DEMO_DEVICE = "Demo tape machine · 2 tracks"


def shown(name: str) -> str:
    """Device / API name for display: the demo names translated (the stored names stay English)."""
    from .i18n import L
    if name == DEMO_API:
        return L("Demo (máy băng giả lập)", "Demo (simulated tape machine)")
    if name == DEMO_DEVICE:
        return L("Máy băng demo · 2 track", "Demo tape machine · 2 tracks")
    return name


# --------------------------------------------------------------------------- device listing
@dataclass
class DeviceInfo:
    index: int
    name: str
    hostapi: str
    max_in: int
    max_out: int
    default_sr: float


def host_apis() -> list[str]:
    apis = []
    if sd is not None:
        try:
            for a in sd.query_hostapis():
                if a.get("devices"):
                    apis.append(a["name"])
        except Exception:  # noqa: BLE001
            pass
    # preferred order
    pref = ["ASIO", "Core Audio", "Windows WASAPI", "Windows WDM-KS", "Windows DirectSound", "MME",
            "JACK Audio Connection Kit", "ALSA"]      # Linux: JACK (or PipeWire's JACK) first, then ALSA
    apis.sort(key=lambda n: pref.index(n) if n in pref else 50)
    apis.append(DEMO_API)
    return apis


def devices(api: str) -> list[DeviceInfo]:
    if api == DEMO_API:
        return [DeviceInfo(-1, DEMO_DEVICE, DEMO_API, 24, 24, 48000.0)]
    out = []
    if sd is None:
        return out
    try:
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            an = apis[d["hostapi"]]["name"]
            if an == api:
                out.append(DeviceInfo(i, d["name"], an, int(d["max_input_channels"]), int(d["max_output_channels"]),
                                      float(d["default_samplerate"])))
    except Exception:  # noqa: BLE001
        pass
    return out


@dataclass
class AudioConfig:
    api: str = DEMO_API
    in_name: str = DEMO_DEVICE
    out_name: str = DEMO_DEVICE
    fs: int = 0                     # 0 = the interface's own rate (USB interfaces often can't be switched by an app)
    blocksize: int = 0              # 0 = let the driver choose
    n_in: int = 2                   # input channels to open (tape tracks are mapped onto these)
    n_out: int = 2                  # output channels to open
    gen_level_limit: float = 0.0    # dBFS safety cap for the generator


# --------------------------------------------------------------------------- sources
class Source:
    """Renders output blocks: (frames, k) and `targets[k]` = list of physical output channels."""
    targets: list[list[int]] = []

    def __init__(self, fade_ms: float = 50.0):
        self._fade_ms = fade_ms
        self._g = 0.0
        self._stop = False
        self.done = False

    def stop(self):
        self._stop = True

    def _gain_ramp(self, frames: int, fs: float) -> np.ndarray:
        step = 1.0 / max(1.0, self._fade_ms * 1e-3 * fs)
        target = 0.0 if self._stop else 1.0
        if self._g == target:
            g = np.full(frames, target)
        else:
            g = self._g + np.arange(1, frames + 1) * (step if target > self._g else -step)
            g = np.clip(g, 0.0, 1.0)
        self._g = float(g[-1])
        if self._stop and self._g <= 0.0:
            self.done = True
        return g

    def render(self, frames: int, fs: float) -> np.ndarray:  # pragma: no cover — overridden
        raise NotImplementedError


class NoiseSource(Source):
    """Periodic noise (pink or white) — `period` is the exact loop length, so transfer functions can be taken
    from any window of whole periods. level_dbfs is the RMS level re a 0 dBFS sine."""

    def __init__(self, kind: str, level_dbfs: float, targets: list[int], fs: float, period: int = 1 << 16):
        super().__init__()
        from .analysis import periodic_pink
        if kind == "pink":
            # past the top of the measured band so its edge is still excited (20 kHz, or 35 kHz at 88.2 / 96 kHz)
            base = periodic_pink(period, fs, f2=38000.0 if fs >= 88200 else 22000.0)
        else:
            base = np.random.default_rng(3).standard_normal(period)
            base = base / np.sqrt(np.mean(base ** 2)) / np.sqrt(2)
        self.ref = base
        self.period = period
        self.buf = np.clip(base * 10 ** (level_dbfs / 20.0), -1, 1)
        self.pos = 0
        self.targets = [list(targets)]

    def render(self, frames, fs):
        idx = (self.pos + np.arange(frames)) % len(self.buf)
        self.pos = int((self.pos + frames) % len(self.buf))
        return (self.buf[idx] * self._gain_ramp(frames, fs))[:, None]


class SineSource(Source):
    """Sine on several outputs; `levels_dbfs` may give a different level per target channel (calibrated dBu)."""

    def __init__(self, freq: float, level_dbfs: float, targets: list[int], levels_dbfs: list[float] | None = None):
        super().__init__(fade_ms=30.0)
        self.freq, self.ph = freq, 0.0
        lv = levels_dbfs if levels_dbfs is not None else [level_dbfs] * len(targets)
        self.amps = np.array([min(1.0, 10 ** (v / 20.0)) for v in lv])
        self.targets = [[t] for t in targets]

    def set_freq(self, f: float):
        self.freq = f

    def render(self, frames, fs):
        w = 2 * np.pi * self.freq / fs
        x = np.sin(self.ph + w * np.arange(frames)) * self._gain_ramp(frames, fs)
        self.ph = float((self.ph + w * frames) % (2 * np.pi))
        return x[:, None] * self.amps[None, :]


class SequenceSource(Source):
    """One-shot (or looping) multi-column play-list, e.g. a measurement Sequence.out."""

    def __init__(self, data: np.ndarray, targets: list[list[int]], loop: bool = False):
        super().__init__(fade_ms=1.0)
        self._g = 1.0
        self.data = np.asarray(data, float)
        if self.data.ndim == 1:
            self.data = self.data[:, None]
        self.targets = targets
        self.pos = 0
        self.loop = loop

    def render(self, frames, fs):
        n = len(self.data)
        if self.loop:
            idx = (self.pos + np.arange(frames)) % n
            self.pos = int((self.pos + frames) % n)
            out = self.data[idx]
        else:
            out = np.zeros((frames, self.data.shape[1]))
            k = max(0, min(frames, n - self.pos))
            if k:
                out[:k] = self.data[self.pos:self.pos + k]
            self.pos += frames
            if self.pos >= n:
                self.done = True
        if self._stop:
            out = out * self._gain_ramp(frames, fs)[:, None]
        return out


# --------------------------------------------------------------------------- engine base
class EngineBase:
    def __init__(self, cfg: AudioConfig):
        self.cfg = cfg
        self.fs = float(cfg.fs or 48000)
        self.device_fs = self.fs       # the rate the hardware really runs at (≠ fs when the OS resamples)
        self.n_in = 2
        self.n_out = 2
        self.cap = 0
        self.ring = np.zeros((1, 1), np.float32)
        self.total = 0                 # frames written into the ring since start
        self.source: Source | None = None
        self.xruns = 0
        self.peak = np.zeros(2)        # running peak per input channel (reset in meters())
        self.out_peak = 0.0
        self.running = False
        self.error = ""
        self._lock = threading.Lock()

    # ---- ring
    def _alloc(self, n_in: int, seconds: float = 24.0):
        self.n_in = max(1, n_in)
        self.cap = int(self.fs * seconds)
        self.ring = np.zeros((self.cap, self.n_in), np.float32)
        self.total = 0
        self.peak = np.zeros(self.n_in)

    def _write_in(self, block: np.ndarray):
        n = len(block)
        if n == 0:
            return
        i = self.total % self.cap
        k = min(n, self.cap - i)
        self.ring[i:i + k] = block[:k]
        if k < n:
            self.ring[:n - k] = block[k:]
        self.peak = np.maximum(self.peak, np.max(np.abs(block), axis=0))
        self.total += n

    def read(self, start: int, n: int) -> np.ndarray | None:
        """Frames [start, start+n) of the input (all channels); None if not yet recorded or overwritten."""
        end = start + n
        tot = self.total
        if end > tot or start < tot - self.cap or start < 0:
            return None
        i = start % self.cap
        k = min(n, self.cap - i)
        out = np.empty((n, self.n_in), np.float32)
        out[:k] = self.ring[i:i + k]
        if k < n:
            out[k:] = self.ring[:n - k]
        return out

    def read_latest(self, n: int) -> np.ndarray | None:
        tot = self.total
        if tot < n:
            return None
        return self.read(tot - n, n)

    def channel(self, data: np.ndarray, ch: int) -> np.ndarray:
        if data is None or ch < 0 or ch >= data.shape[1]:
            return np.zeros(0 if data is None else len(data), np.float32)
        return data[:, ch]

    # ---- output
    def _render_out(self, frames: int) -> np.ndarray:
        out = np.zeros((frames, self.n_out), np.float32)
        src = self.source
        if src is not None:
            try:
                blk = src.render(frames, self.fs)
                for k, tg in enumerate(src.targets):
                    for ch in tg:
                        if 0 <= ch < self.n_out:
                            out[:, ch] += blk[:, k]
                if src.done:
                    self.source = None
            except Exception:  # noqa: BLE001 — never kill the audio thread
                self.source = None
        np.clip(out, -1.0, 1.0, out=out)
        if frames:
            self.out_peak = max(self.out_peak, float(np.max(np.abs(out))))
        return out

    def set_source(self, src: Source | None):
        old = self.source
        if old is not None and src is not None and old is not src:
            old.stop()
        self.source = src

    def stop_source(self):
        if self.source is not None:
            self.source.stop()

    def play_sequence(self, data: np.ndarray, targets: list[list[int]]) -> int:
        """Start a one-shot play-list now; returns the input frame index at that moment."""
        start = self.total
        self.source = SequenceSource(data, targets)
        return start

    def meters(self) -> tuple[np.ndarray, float]:
        p = self.peak.copy()
        o = self.out_peak
        self.peak[:] = 0
        self.out_peak = 0.0
        return p, o

    def latency_s(self) -> float:
        return 0.0

    def latency_io(self) -> tuple[float, float]:
        return 0.0, 0.0

    def start(self):  # pragma: no cover
        raise NotImplementedError

    def stop(self):  # pragma: no cover
        raise NotImplementedError


# --------------------------------------------------------------------------- PortAudio engine
RESAMPLING_APIS = ("MME", "Windows DirectSound")      # the OS converts to the device's own rate without telling


def stream_latency(api: str, blocksize: int):
    """Suggested latency per direction. Measured on a Flex 10 (Core Audio, 96 kHz) with the interpreter kept busy:
    no dropouts down to 'low' (26 ms round trip); 'high' gave 134 ms. 12 ms keeps a margin for slower machines.
    The OS-mixed Windows APIs and ALSA get 30 ms. A buffer size chosen on the Audio page: as low as it allows."""
    if blocksize:
        return "low"
    if api in ("Core Audio", "ASIO", "JACK Audio Connection Kit"):
        return 0.012
    return 0.03


def rescan():
    """Restart PortAudio so devices plugged in and sample-rate changes made outside the app show up.
    Only call it with no stream open."""
    if sd is None:
        return
    try:
        sd._terminate()
        sd._initialize()
    except Exception:  # noqa: BLE001
        pass


class RateError(RuntimeError):
    """The interface runs at another rate and can't be switched from the app."""

    def __init__(self, device: str, current: float, wanted: float):
        from .i18n import L
        self.device, self.current, self.wanted = device, current, wanted
        super().__init__(L(f"‘{device}’ đang chạy {current / 1000:g} kHz và app không đổi được sang {wanted / 1000:g} kHz. "
                           f"Đổi tần số trên interface (bảng điều khiển của nó, hoặc Audio MIDI Setup trên Mac), rồi bấm "
                           f"Quét lại — hoặc chọn ‘Theo interface’.",
                           f"‘{device}’ runs at {current / 1000:g} kHz and the app can't switch it to {wanted / 1000:g} kHz. "
                           f"Set the rate on the interface (its control panel, or Audio MIDI Setup on a Mac), then press "
                           f"Rescan — or choose ‘Interface rate’."))


class PortAudioEngine(EngineBase):
    def __init__(self, cfg: AudioConfig):
        super().__init__(cfg)
        self.streams = []

    def _find(self, name: str, need_in: bool) -> DeviceInfo | None:
        for d in devices(self.cfg.api):
            if d.name == name and ((d.max_in > 0) if need_in else (d.max_out > 0)):
                return d
        return None

    def start(self):
        if sd is None:
            raise RuntimeError("PortAudio / sounddevice not available: " + SD_ERROR)
        di = self._find(self.cfg.in_name, True)
        do = self._find(self.cfg.out_name, False)
        if di is None or do is None:
            raise RuntimeError("device not found")
        n_in = max(1, min(di.max_in, self.cfg.n_in))
        n_out = max(1, min(do.max_out, max(self.cfg.n_out, 1)))
        self.n_out = n_out
        dev_sr = float(di.default_sr or do.default_sr or 48000.0)
        want = float(self.cfg.fs) if self.cfg.fs else dev_sr          # 0 = whatever the interface runs at
        self.fs = want
        self.device_fs = dev_sr if self.cfg.api in RESAMPLING_APIS else want
        self._alloc(n_in)
        bs = self.cfg.blocksize or 0
        extra = None
        if self.cfg.api == "Core Audio" and abs(want - dev_sr) > 0.5:
            # ask Core Audio to switch the device, and fail rather than resample: a resampled 96 kHz stream from a
            # 48 kHz device has nothing above 24 kHz and would make the extended response meaningless
            try:
                extra = sd.CoreAudioSettings(change_device_parameters=True, fail_if_conversion_required=True)
            except Exception:  # noqa: BLE001
                extra = None
        try:
            self._open(di, do, n_in, n_out, bs, extra)
        except Exception as e:
            self.stop()
            if abs(want - dev_sr) > 0.5:
                raise RateError(di.name, dev_sr, want) from e
            raise
        self.running = True

    def _open(self, di, do, n_in, n_out, bs, extra):
        if di.index == do.index:
            def cb(indata, outdata, frames, t, status):
                if status:
                    self.xruns += 1
                self._write_in(indata)
                outdata[:] = self._render_out(frames)
            s = sd.Stream(device=(di.index, do.index), samplerate=self.fs, blocksize=bs, dtype="float32",
                          channels=(n_in, n_out), latency=stream_latency(self.cfg.api, bs), callback=cb,
                          extra_settings=(extra, extra) if extra is not None else None)
            self.streams = [s]
        else:
            if self.cfg.api == "ASIO":
                raise RuntimeError("ASIO: input and output must be the same device")

            def cbi(indata, frames, t, status):
                if status:
                    self.xruns += 1
                self._write_in(indata)

            def cbo(outdata, frames, t, status):
                if status:
                    self.xruns += 1
                outdata[:] = self._render_out(frames)
            si = sd.InputStream(device=di.index, samplerate=self.fs, blocksize=bs, dtype="float32", channels=n_in,
                                latency=stream_latency(self.cfg.api, bs), callback=cbi, extra_settings=extra)
            self.streams = [si]
            so = sd.OutputStream(device=do.index, samplerate=self.fs, blocksize=bs, dtype="float32",
                                 channels=n_out, latency=stream_latency(self.cfg.api, bs), callback=cbo,
                                 extra_settings=extra)
            self.streams = [si, so]
        for s in self.streams:
            s.start()

    def stop(self):
        for s in self.streams:
            try:
                s.stop()
                s.close()
            except Exception:  # noqa: BLE001
                pass
        self.streams = []
        self.running = False

    def latency_s(self) -> float:
        return sum(self.latency_io())

    def latency_io(self) -> tuple[float, float]:
        """(input, output) latency in seconds as PortAudio reports it."""
        try:
            if len(self.streams) == 1:
                v = self.streams[0].latency
                return (float(v[0]), float(v[1])) if isinstance(v, (tuple, list)) else (float(v), 0.0)
            if len(self.streams) == 2:
                return float(self.streams[0].latency), float(self.streams[1].latency)
        except Exception:  # noqa: BLE001
            pass
        return 0.0, 0.0




def make_engine(cfg: AudioConfig, realtime: bool = True) -> EngineBase:
    if cfg.api == DEMO_API:
        from .tapesim import TapeSimEngine
        return TapeSimEngine(cfg, realtime)
    return PortAudioEngine(cfg)

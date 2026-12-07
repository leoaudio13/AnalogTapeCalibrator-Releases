"""AnalogTapeCalibrator — Clarity Productions. Engineered for Clarity."""
import os
import sys


def selftest() -> int:
    """`AnalogTapeCalibrator --selftest`: start everything headless and exit — the build runs it once per CPU
    architecture (arm64 natively, x86_64 under Rosetta) to prove both halves of the universal app work."""
    import platform
    import tempfile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["ATC_SETTINGS_INI"] = os.path.join(tempfile.mkdtemp(prefix="atc-selftest-"), "s.ini")
    os.environ["ATC_UPDATE_CHECK"] = "0"

    import numpy as np
    import PySide6
    from atc import VERSION, analysis, audio, i18n
    from atc.tapesim import TapeSim
    i18n.set_lang("en")
    sim = TapeSim(2)
    y = np.vstack([sim.process(np.zeros((1024, 2))) for _ in range(120)])
    fr = analysis.analyze_block(y[-16384:], 48000.0)
    assert fr.valid and abs(fr.freq - 1000) < 5, fr.freq
    from atc.gui.app import MainWindow, setup_app
    app = setup_app([sys.argv[0]])
    w = MainWindow(start_engine=False)
    app.processEvents()
    w.close()
    pa = audio.sd.get_portaudio_version()[1] if audio.sd is not None else "MISSING: " + audio.SD_ERROR
    # the self-updater needs its own CA bundle inside the packaged app (HTTPS to GitHub)
    import certifi
    from atc import updater
    assert os.path.exists(certifi.where()) and updater._ssl_context() is not None, "certifi CA bundle missing"
    line = (f"SELFTEST OK · AnalogTapeCalibrator {VERSION} · {platform.machine()} · numpy {np.__version__} · "
            f"PySide6 {PySide6.__version__} · {pa} · updater ok")
    print(line)
    out_file = os.environ.get("ATC_SELFTEST_OUT")
    if out_file:                    # windowed Windows builds have no console: the build reads this file
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(line + "\n")
    return 0 if audio.sd is not None else 3


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from PySide6.QtCore import QSettings

    from atc import APP_NAME, COMPANY, i18n

    # The UI language must be chosen before the GUI modules are imported (texts are translated at import time)
    i18n.set_lang(QSettings(COMPANY, APP_NAME).value("ui/lang", "en"))

    from atc.gui.app import main  # noqa: E402

    sys.exit(main())

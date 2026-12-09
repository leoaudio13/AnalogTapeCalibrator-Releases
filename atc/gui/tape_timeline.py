"""The calibration tape, section by section: what is playing now, what each wizard step uses, what is measured."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QVBoxLayout, QWidget

from .. import tapeprog as TP
from ..i18n import L
from . import theme
from .common import LiveText
from ..numfmt import nz

# which sections each repro step works on (highlighted in the strip)
STEP_ROLES = {
    "rep_level": ("ref", "ref_end"),
    "rep_az": ("az_gain", "az_coarse", "az_fine", "az_gain2", "az_10k"),
    "rep_hf": ("az_coarse", "az_fine", "az_10k"),
    "rep_resp": ("resp",),
}
TAPE_STEPS = tuple(STEP_ROLES)


def step_uses(step: str, sec: TP.Section) -> bool:
    if step == "rep_hf":
        return sec.hf
    return sec.role in STEP_ROLES.get(step, ())


class _Strip(QWidget):
    def __init__(self, box: "TapeTimeline"):
        super().__init__()
        self.box = box
        self.setFixedHeight(34)
        self.setMinimumWidth(200)

    def sizeHint(self) -> QSize:
        return QSize(600, 34)

    def paintEvent(self, _):
        st = self.box.state
        fo = st.follower
        prog = fo.prog if fo is not None else []
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not prog:
            p.end()
            return
        w = self.width() - 2
        # widths: proportional to duration, at least 22 px each
        dur = [max(s.dur, 1.0) for s in prog]
        minw = 22.0
        tot = sum(dur)
        free = max(0.0, w - minw * len(prog))
        xs = [0.0]
        for d in dur:
            xs.append(xs[-1] + minw + free * d / tot)
        f = QFont(self.font())
        f.setPixelSize(theme.px(10))
        p.setFont(f)
        for i, s in enumerate(prog):
            r = QRectF(1 + xs[i] + 1, 4, xs[i + 1] - xs[i] - 2, 26)
            uses = step_uses(self.box.step, s)
            cur = fo.cur == i
            done = fo.measured(i)
            if cur and fo.active:
                bg = QColor(theme.ACCENT)
            elif cur:
                bg = QColor(theme.ACCENT)
                bg.setAlpha(110)
            elif uses:
                bg = QColor(theme.TL_CUR)
            else:
                bg = QColor(theme.TL_USE)
            p.setPen(QPen(QColor(theme.ACCENT if uses else theme.BORDER), 1.6 if uses else 1))
            p.setBrush(bg)
            p.drawRoundedRect(r, 4, 4)
            txt = s.label().replace(" kHz", "k").replace(" Hz", "")
            if done:
                txt = "✓" + txt
            p.setPen(QColor(theme.TL_CUR_TEXT if cur and fo.active else (theme.TEXT if uses else theme.MUTED)))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)
        p.end()


class TapeTimeline(QWidget):
    """Strip of the tape's sections + one line: now playing, time left, next; 'Follow the tape' switch."""

    def __init__(self, page, step: str):
        super().__init__()
        self.page = page
        self.state = page.state
        self.step = step
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.strip = _Strip(self)
        v.addWidget(self.strip)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        self.now = LiveText("", lines=1, muted=True, px=12)
        h.addWidget(self.now, 1)
        self.follow = QCheckBox(L("Theo băng (tự chuyển bước)", "Follow the tape (switch steps)"))
        self.follow.setToolTip(L("Khi băng chạy sang phần mới, wizard tự chuyển sang bước dùng phần đó.",
                                 "When the tape moves on to a new section, the wizard moves to the step that uses it."))
        h.addWidget(self.follow)
        self.follow.setVisible(bool(getattr(page, "follow_demo", False)))   # only the wizard has steps to switch
        v.addLayout(h)
        self.follow.toggled.connect(self._follow)
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.refresh)

    def _follow(self, on):
        s = self.state.setup
        if s.follow_tape != on:
            s.follow_tape = on
            self.state.save_setup()

    def showEvent(self, e):
        super().showEvent(e)
        self.follow.blockSignals(True)
        self.follow.setChecked(self.state.setup.follow_tape)
        self.follow.blockSignals(False)
        self.timer.start()
        self.refresh()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def refresh(self):
        fo = self.state.follower
        self.setVisible(fo is not None)
        if fo is None:
            return
        self.strip.update()
        cur = fo.current()
        if cur is None:
            first = [s for s in fo.prog if step_uses(self.step, s)]
            self.now.setText(L("Chưa nhận ra phần nào — phát băng hiệu chuẩn", "No section recognised yet — play the "
                               "calibration tape") + (f" · {L('bước này dùng', 'this step uses')}: "
                                                      + ", ".join(s.label() for s in first[:4]) if first else ""))
            return
        rem = fo.remaining()
        nxt = fo.next_section()
        state = "▶" if fo.active else "⏸"
        txt = f"{state} <b>{cur.label()}</b> · {cur.role_name()}"
        if fo.active and rem is not None and rem >= 0.5:
            txt += f" · ~{rem:.0f} s " + L("còn lại", "left")
        if nxt is not None:
            txt += f" · {L('tiếp', 'next')}: {nxt.label()}"
        if fo.speed_known and abs(fo.speed - 1) > 0.002:
            txt += f" · {L('tốc độ băng', 'tape speed')} {nz((fo.speed - 1) * 100, 2):+.2f} %"
        self.now.setText(txt)

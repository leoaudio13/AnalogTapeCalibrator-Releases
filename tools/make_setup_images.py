"""Draw the Windows installer pictures (Inno Setup wizard images, 24-bit BMP) — run once, results go to assets/.

    python tools/make_setup_images.py
Clarity Productions — Engineered for Clarity.
"""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = os.path.join(ROOT, "assets")
BG = (20, 22, 26)
BG2 = (30, 33, 39)
ACCENT = (255, 166, 43)
FONT_DIRS = ["/usr/share/fonts/opentype/inter", "/usr/share/fonts/truetype/dejavu",
             "/System/Library/Fonts", "C:/Windows/Fonts"]


def font(names, size):
    for d in FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def side(scale: int) -> Image.Image:
    w, h = 164 * scale, 314 * scale
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    for y in range(h):                                  # soft vertical gradient
        t = y / h
        c = tuple(int(BG2[i] * (1 - t) + BG[i] * t) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    d.rectangle([0, 0, 3 * scale, h], fill=ACCENT)      # amber edge
    icon = Image.open(os.path.join(A, "icon.png")).convert("RGBA").resize((92 * scale, 92 * scale), Image.LANCZOS)
    im.paste(icon, ((w - icon.width) // 2, 34 * scale), icon)
    bold = font(["Inter-Bold.otf", "DejaVuSans-Bold.ttf", "segoeuib.ttf"], 12 * scale)
    reg = font(["Inter-Regular.otf", "DejaVuSans.ttf", "segoeui.ttf"], 9 * scale)
    ital = font(["Inter-Italic.otf", "Inter-MediumItalic.otf", "DejaVuSans-Oblique.ttf", "segoeuii.ttf"], 10 * scale)

    def center(text, y, f, fill):
        tw = d.textlength(text, font=f)
        d.text(((w - tw) / 2, y), text, font=f, fill=fill)
    center("AnalogTapeCalibrator", 140 * scale, bold, (245, 245, 245))
    center("Tape machine alignment", 164 * scale, reg, (170, 176, 186))
    center("with MRL calibration tapes", 176 * scale, reg, (170, 176, 186))
    logo = Image.open(os.path.join(A, "clarity_logo.png")).convert("RGBA")
    lw = 120 * scale
    logo = logo.resize((lw, int(logo.height * lw / logo.width)), Image.LANCZOS)
    im.paste(logo, ((w - lw) // 2, 248 * scale), logo)
    center("Engineered for Clarity.", 286 * scale, ital, ACCENT)
    return im


def small(scale: int) -> Image.Image:
    s = 55 * scale
    im = Image.new("RGB", (s, s), (255, 255, 255))     # sits on the white header strip
    icon = Image.open(os.path.join(A, "icon.png")).convert("RGBA").resize((s - 4 * scale, s - 4 * scale), Image.LANCZOS)
    im.paste(icon, (2 * scale, 2 * scale), icon)
    return im


if __name__ == "__main__":
    side(1).save(os.path.join(A, "setup_side.bmp"))
    side(2).save(os.path.join(A, "setup_side_2x.bmp"))
    small(1).save(os.path.join(A, "setup_small.bmp"))
    small(2).save(os.path.join(A, "setup_small_2x.bmp"))
    print("ok")

"""Render the installer from the app's existing line icon and color system.

Only code-native shapes and typography are used. No runtime/user data is read.
Run with the project's build environment when changing installer artwork.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "installer"
OUT.mkdir(parents=True, exist_ok=True)
SCALE = 3
BG, CARD, TEXT, SUB = "#F6F8FA", "#FFFFFF", "#182B35", "#627681"
PRIMARY, SOFT, BORDER = "#087F72", "#E2F2ED", "#E3E9ED"
FONT = Path("C:/Windows/Fonts/msyh.ttc")


def rounded(name, size, fill, outline=None, radius=10, background=BG):
    im = Image.new("RGB", tuple(x * SCALE for x in size), background)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((1, 1, im.width-2, im.height-2), radius=radius*SCALE,
                           fill=fill, outline=outline, width=SCALE if outline else 1)
    im.save(OUT / f"{name}.png")


rounded("card", (600, 350), CARD, BORDER, 14)
rounded("step-active", (150, 42), SOFT, radius=8, background=CARD)
rounded("note", (530, 46), SOFT, radius=8, background=CARD)

for name, caption, primary in (("next", "下一步", True), ("install", "开始安装", True),
                               ("finish", "完成", True), ("back", "上一步", False),
                               ("cancel", "取消", False)):
    im = Image.new("RGB", (120*SCALE, 40*SCALE), BG)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((SCALE, SCALE, im.width-SCALE-1, im.height-SCALE-1),
                           radius=8*SCALE, fill=PRIMARY if primary else CARD,
                           outline=PRIMARY if primary else BORDER, width=SCALE)
    font = ImageFont.truetype(str(FONT), 14*SCALE)
    draw.text((im.width/2, im.height/2), caption, font=font,
              fill=CARD if primary else TEXT, anchor="mm")
    im.save(OUT / f"button-{name}.png")

# Match fineops_ui.icon's chart/report/check strokes rather than inventing a logo.
for name in ("chart", "report", "check"):
    im = Image.new("RGB", (120, 120), CARD)
    d = ImageDraw.Draw(im)

    def line(points):
        d.line([(x*5, y*5) for x, y in points], fill=PRIMARY, width=7, joint="curve")

    if name == "chart":
        line([(4, 3), (4, 21), (22, 21)])
        for x, y in ((8, 11), (13, 7), (18, 3)):
            line([(x, 16), (x, y)])
    elif name == "report":
        d.rounded_rectangle((25, 15, 95, 105), radius=10, outline=PRIMARY, width=7)
        for y, end in ((8, 15), (12, 15), (16, 12)):
            line([(9, y), (end, y)])
    else:
        line([(5, 12), (10, 17), (20, 6)])
    im.save(OUT / f"{name}.png")

print(f"Rendered {len(list(OUT.glob('*.png')))} installer assets in {OUT}")

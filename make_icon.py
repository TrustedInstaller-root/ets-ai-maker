# -*- coding: utf-8 -*-
"""Build embed/assets/app.ico from the high-resolution logo master.

The master PNG (assets/app_icon_1024.png) is generated from the website's
logo-mark.svg and saved at 1024x1024.  Keep it next to this script when
regenerating the Windows icon set.
"""
import os
from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MASTER = os.path.join(BASE_DIR, "assets", "app_icon_1024.png")
OUT = os.path.join(BASE_DIR, "embed", "assets", "app.ico")
SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (96, 96), (128, 128), (256, 256)]

def main():
    if not os.path.isfile(MASTER):
        raise SystemExit("找不到高分辨率图标母版：%s" % MASTER)
    im = Image.open(MASTER).convert("RGBA")
    # 裁掉透明边，让图形在任务栏和资源管理器的小尺寸图标里更饱满。
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    side = max(im.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    ico_base = square.resize((256, 256), Image.Resampling.LANCZOS)
    ico_base.save(OUT, format="ICO", sizes=SIZES)
    print("icon ok:", OUT)
    print("sizes:", sorted(Image.open(OUT).ico.sizes()))

if __name__ == "__main__":
    main()

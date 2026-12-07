"""The app icon, drawn in code: red (PDF), blue (Word) and green (Excel) pages dropping into a folder.

    python desktop/icon.py    ->  build/icon.png (the app) and frontend/public/icon.png (the browser tab)
"""
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
S = 2048  # drawn large, then shrunk, so the edges are smooth


def gradient(top_left, bottom_right):
    ramp = Image.linear_gradient("L").resize((S, S))
    mask = ImageChops.add(ramp, ramp.rotate(90), scale=2)  # 0 at the top left, 255 at the bottom right
    return Image.composite(Image.new("RGBA", (S, S), bottom_right), Image.new("RGBA", (S, S), top_left), mask)


def shape(box, radius):
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    return mask


def paste(img, fill, mask, shadow=0):
    if shadow:
        soft = ImageChops.offset(mask, 0, shadow).filter(ImageFilter.GaussianBlur(shadow))
        img.paste((40, 10, 90, 255), (0, 0), soft.point(lambda v: v * 0.4))
    img.paste(fill, (0, 0), mask)


def page(img, colour, centre, angle):
    sheet = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(sheet)
    x, y, w, h = S // 2, S // 2, 500, 660
    d.rounded_rectangle((x - w // 2, y - h // 2, x + w // 2, y + h // 2), radius=70, fill=colour)
    for i, length in enumerate((330, 250)):
        top = y - h // 2 + 90 + i * 100
        d.rounded_rectangle((x - 175, top, x - 175 + length, top + 46), radius=23, fill=(255, 255, 255, 235))
    sheet = sheet.rotate(angle, resample=Image.BICUBIC, translate=(centre[0] - x, centre[1] - y))
    paste(img, sheet, sheet.getchannel("A"), shadow=24)


def sparkle(img, cx, cy, r, colour):
    points = []
    for i in range(400):  # a four-pointed star with curved-in sides
        a = i / 400 * 2 * math.pi
        c, s = math.cos(a), math.sin(a)
        points.append((cx + r * c ** 3, cy + r * s ** 3))
    ImageDraw.Draw(img).polygon(points, fill=colour)


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    paste(img, gradient((109, 40, 217, 255), (249, 115, 22, 255)), shape((64, 64, S - 64, S - 64), 460))
    # folder, back
    back = ImageChops.lighter(shape((330, 760, 900, 1100), 90), shape((330, 880, 1718, 1640), 120))
    paste(img, (255, 214, 102, 255), back, shadow=40)
    page(img, (239, 68, 68, 255), (650, 850), 17)
    page(img, (34, 197, 94, 255), (1400, 850), -17)
    page(img, (59, 130, 246, 255), (1024, 800), 0)
    # folder, front
    front = shape((290, 1090, S - 290, 1720), 130)
    paste(img, gradient((255, 255, 255, 255), (255, 226, 190, 255)), front, shadow=36)
    sparkle(img, 1024, 1405, 215, (124, 58, 237, 255))
    sparkle(img, 1270, 1270, 85, (249, 115, 22, 255))
    sparkle(img, 1640, 420, 200, (255, 255, 255, 255))
    sparkle(img, 385, 430, 105, (255, 255, 255, 220))
    return img.resize((1024, 1024), Image.LANCZOS)


def make() -> Path:
    img = draw()
    app = ROOT / "build" / "icon.png"
    tab = ROOT / "frontend" / "public" / "icon.png"
    for path in (app, tab):
        path.parent.mkdir(parents=True, exist_ok=True)
    img.save(app)
    img.resize((256, 256), Image.LANCZOS).save(tab)
    return app


if __name__ == "__main__":
    print(make())

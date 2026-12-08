"""Joins previews into numbered sheets, so Claude can label many photos or videos by opening one picture."""
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH = 1536  # Claude shrinks anything much larger, so more pixels would be wasted


def _font(size: int):
    try:
        return ImageFont.truetype("arialbd.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


def make_sheets(items: list[tuple[str, list[Image.Image]]], out_dir: Path, per_sheet: int, cols: int) -> list[Path]:
    """items: (number shown on the cell, its frames). A photo has one frame; a video has several, side by side."""
    if not items:
        return []
    frames = max(len(f) for _, f in items)
    side = WIDTH // cols // frames
    cell_w, gap = side * frames, 6
    font = _font(26)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for start in range(0, len(items), per_sheet):
        group = items[start:start + per_sheet]
        rows = (len(group) + cols - 1) // cols
        sheet = Image.new("RGB", (cell_w * cols, side * rows), (255, 255, 255))
        d = ImageDraw.Draw(sheet)
        for i, (number, pics) in enumerate(group):
            x, y = (i % cols) * cell_w, (i // cols) * side
            d.rectangle((x, y, x + cell_w - gap, y + side - gap), fill=(40, 40, 44))
            for j, pic in enumerate(pics):
                p = pic.copy()
                p.thumbnail((side - gap, side - gap))
                sheet.paste(p, (x + j * side + (side - gap - p.width) // 2, y + (side - gap - p.height) // 2))
            w = d.textlength(number, font=font)
            d.rectangle((x, y, x + w + 14, y + 34), fill=(0, 0, 0))
            d.text((x + 7, y + 3), number, fill=(255, 230, 0), font=font)
        path = out_dir / f"sheet-{uuid.uuid4().hex[:12]}.jpg"
        sheet.save(path, "JPEG", quality=82)
        paths.append(path)
    return paths

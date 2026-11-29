import sys
from pathlib import Path
from PIL import Image, ImageEnhance, ImageOps

# High-contrast character ramp from darkest to lightest (for dark terminal backgrounds,
# brighter pixels map to denser characters so the subject stands out clearly).
ASCII_CHARS = " .:-=+*#%@"


def image_to_ascii(
    image_path: str | Path,
    height: int = 35,
    width: int = 48,
    crop_box: tuple[float, float, float, float] | None = (0.22, 0.30, 0.90, 0.98),
    contrast: float = 1.8,
) -> str:
    """Convert an image into a fixed-height, high-contrast ASCII art block."""
    img = Image.open(image_path).convert("L")

    if crop_box is not None:
        w, h = img.size
        left = int(w * crop_box[0])
        top = int(h * crop_box[1])
        right = int(w * crop_box[2])
        bottom = int(h * crop_box[3])
        img = img.crop((left, top, right, bottom))

    img = ImageOps.autocontrast(img, cutoff=2)
    img = ImageEnhance.Contrast(img).enhance(contrast)
    img = img.resize((width, height), Image.Resampling.LANCZOS)

    lines = []
    scale = len(ASCII_CHARS) - 1
    for y in range(height):
        row = "".join(ASCII_CHARS[img.getpixel((x, y)) * scale // 255] for x in range(width))
        lines.append(row)
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("my_photo.jpg")
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("ascii.txt")
    ascii_art = image_to_ascii(src, height=35, width=48)
    out.write_text(ascii_art, encoding="utf-8")
    print(f"Wrote {out} ({len(ascii_art.splitlines())} lines)")

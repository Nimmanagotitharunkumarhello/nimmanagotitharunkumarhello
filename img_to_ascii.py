import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageOps

# Inverted ramp for dark mode: index 0 is '@', last index is ' '.
# We index with (255 - luminance) so bright skin tones get dense characters ('@', '%', '#')
# and dark hair/shadows get sparse characters ('.', ':', ' '), while masked background is ' '.
ASCII_CHARS = "@%#*+=-:. "


def remove_background_to_black(image_path: str | Path) -> Image.Image:
    """Segment head & shoulders using OpenCV GrabCut and set background to pure #000000."""
    bgr = cv2.imread(str(image_path))
    if bgr is None:
        raise FileNotFoundError(f"Could not read image: {image_path}")

    h, w = bgr.shape[:2]
    mask = np.zeros((h, w), np.uint8)

    # Initialize GrabCut with a portrait bounding box (keeps left/right/top margins as background)
    rect = (int(w * 0.06), int(h * 0.02), int(w * 0.88), int(h * 0.98))
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(bgr, mask, rect, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_RECT)

    # Refine with explicit sure-background borders on left/right/top edges and sure-foreground center
    mask[: int(h * 0.35), : int(w * 0.08)] = cv2.GC_BGD
    mask[: int(h * 0.35), int(w * 0.92) :] = cv2.GC_BGD
    mask[int(h * 0.20) : int(h * 0.85), int(w * 0.25) : int(w * 0.75)] = cv2.GC_FGD
    cv2.grabCut(bgr, mask, None, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_MASK)

    fg_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

    # Smooth edges and remove small background islands
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel)

    result = np.zeros_like(bgr)
    result[fg_mask == 255] = bgr[fg_mask == 255]

    rgb = cv2.cvtColor(result, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def image_to_ascii(
    image_path: str | Path,
    height: int = 35,
    width: int = 48,
    contrast: float = 1.4,
) -> str:
    """Convert a portrait into a 35-line ASCII art block with pure black/blank background."""
    fg_img = remove_background_to_black(image_path)
    gray = fg_img.convert("L")

    # Track pure-black background mask before autocontrast
    fg_resized = gray.resize((width, height), Image.Resampling.LANCZOS)
    fg_arr = np.array(fg_resized)

    enhanced = ImageOps.autocontrast(gray, cutoff=2)
    enhanced = ImageEnhance.Contrast(enhanced).enhance(contrast)
    enhanced = enhanced.resize((width, height), Image.Resampling.LANCZOS)
    lum_arr = np.array(enhanced)

    scale = len(ASCII_CHARS) - 1
    lines = []
    for y in range(height):
        row_chars = []
        for x in range(width):
            if fg_arr[y, x] < 12:
                row_chars.append(" ")
            else:
                # Invert luminance into "@%#*+=-:. " so bright skin -> '@', dark hair -> '.'/' '
                idx = (255 - int(lum_arr[y, x])) * scale // 255
                row_chars.append(ASCII_CHARS[idx])
        lines.append("".join(row_chars))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("me.jpg")
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("ascii.txt")
    ascii_art = image_to_ascii(src, height=35, width=48)
    out.write_text(ascii_art, encoding="utf-8")
    print(f"Wrote {out} ({len(ascii_art.splitlines())} lines)")

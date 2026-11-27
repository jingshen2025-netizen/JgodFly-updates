"""Convert the supplied JgodFly artwork into transparent PNG and Windows icons."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "j-brand-source.png"
ICON = HERE / "j-brand.ico"
WEB = HERE.parent / "web" / "src" / "assets"


def build() -> None:
    original = Image.open(SOURCE).convert("RGB")
    pixels = np.asarray(original)
    brightness = pixels.max(axis=2).astype(np.uint8)
    _, candidate = cv2.threshold(brightness, 20, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(candidate, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("No icon artwork found in source PNG")
    silhouette = np.zeros_like(candidate)
    cv2.drawContours(silhouette, [max(contours, key=cv2.contourArea)], -1, 255, -1)
    silhouette = cv2.GaussianBlur(silhouette, (3, 3), 0.6)

    y, x = np.where(silhouette > 8)
    left, top, right, bottom = x.min(), y.min(), x.max() + 1, y.max() + 1
    art = Image.fromarray(np.dstack((pixels, silhouette)), "RGBA").crop((left, top, right, bottom))
    side = max(art.size)
    padding = round(side * 0.045)
    canvas = Image.new("RGBA", (side + padding * 2, side + padding * 2))
    canvas.alpha_composite(art, ((side - art.width) // 2 + padding,
                                 (side - art.height) // 2 + padding))
    icon = canvas.resize((256, 256), Image.Resampling.LANCZOS)

    WEB.mkdir(parents=True, exist_ok=True)
    icon.save(WEB / "jgodfly-icon.png")
    icon.save(ICON, format="ICO", sizes=[(16, 16), (24, 24), (32, 32),
                                         (48, 48), (64, 64), (128, 128), (256, 256)])
    (WEB / "app.ico").write_bytes(ICON.read_bytes())


if __name__ == "__main__":
    build()
    print(ICON)

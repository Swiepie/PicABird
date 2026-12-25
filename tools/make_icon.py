"""Turns a square drawing into the icons for Mac and Windows: `python -m tools.make_icon drawing.png`."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

FOLDER = Path(__file__).parent.parent / "pickabird" / "icon"


def rounded(drawing: Image.Image, canvas: int, size: int) -> Image.Image:
    """The drawing with Apple's smooth corners, in the middle of a transparent square."""
    fine = np.abs(np.linspace(-1, 1, size * 4)) ** 5
    shape = Image.fromarray(((fine[:, None] + fine[None, :] <= 1) * 255).astype("uint8"))
    picture = drawing.resize((size, size), Image.Resampling.LANCZOS)
    picture.putalpha(shape.resize((size, size), Image.Resampling.BOX))
    result = Image.new("RGBA", (canvas, canvas))
    result.paste(picture, ((canvas - size) // 2,) * 2)
    return result


def main(source: str) -> None:
    with Image.open(source) as image:
        drawing = image.convert("RGB")
    FOLDER.mkdir(exist_ok=True)
    # On a Mac there should be a margin around it: 824 of the 1024 points, like the other icons in the Dock.
    rounded(drawing, 1024, 824).save(FOLDER / "pickabird.icns")
    sizes = [(size, size) for size in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
    rounded(drawing, 256, 256).save(FOLDER / "pickabird.ico", sizes=sizes)


if __name__ == "__main__":
    main(sys.argv[1])

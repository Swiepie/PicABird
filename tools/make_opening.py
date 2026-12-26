"""Puts the pictures of tools/make_opening.js together: `python -m tools.make_opening folder`."""
import sys
from pathlib import Path

from PIL import Image

FOLDER = Path(__file__).parent.parent / "picabird" / "screen"
PER_SECOND = 60


def main(source: str) -> None:
    FOLDER.mkdir(exist_ok=True)
    for part in ("landing", "sitting"):
        first, *others = [Image.open(path).convert("RGBA") for path in sorted(Path(source, part).glob("*.png"))]
        times = [round((i + 1) * 1000 / PER_SECOND) - round(i * 1000 / PER_SECOND) for i in range(len(others) + 1)]
        first.save(FOLDER / f"{part}.webp", save_all=True, append_images=others, duration=times, quality=85)


if __name__ == "__main__":
    main(sys.argv[1])

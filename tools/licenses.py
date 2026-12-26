"""Collects the licence texts of the Python packages in the built app. Runs when building on GitHub."""
import re
import sys
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).parent.parent
TARGET = ROOT / "picabird" / "licences" / "Python and Python packages.txt"
WANTED = re.compile(r"(licen[cs]e|copying|notice|thirdpartynotices)", re.IGNORECASE)


def packages() -> list[str]:
    """What the app needs on this computer, and what that needs in turn."""
    todo = [line for name in ("requirements.txt", "requirements-formats.txt", "requirements-recognition.txt")
            for line in (ROOT / name).read_text("utf-8").splitlines() if line and not line.startswith("#")]
    found = {}
    while todo:
        needed = Requirement(todo.pop())
        name = re.sub(r"[-_.]+", "-", needed.name).lower()
        if name in found or (needed.marker and not needed.marker.evaluate({"extra": ""})):
            continue
        found[name] = needed.name
        todo += distribution(needed.name).requires or []
    return sorted(found)


def texts(name: str) -> list[str]:
    package = distribution(name)
    files = [file for file in package.files or [] if WANTED.match(file.name) and file.suffix not in (".py", ".pyc")]
    about = package.metadata
    licence = about.get("License-Expression") or about.get("License") or ", ".join(
        value for value in about.get_all("Classifier") or [] if value.startswith("License"))
    title = f"{package.name} {package.version} ({licence.splitlines()[0] if licence else 'see the package'})"
    return ["=" * 80, title, *(Path(file.locate()).read_text("utf-8", "replace") for file in files)]


def main() -> None:
    python = next((path for folder in (sys.base_prefix, f"{sys.base_prefix}/lib/python{sys.version_info[0]}.{sys.version_info[1]}")
                   for path in [Path(folder) / "LICENSE.txt", Path(folder) / "LICENSE"] if path.is_file()), None)
    parts = [f"Python {sys.version.split()[0]} (PSF License)", python.read_text("utf-8") if python else "https://docs.python.org/3/license.html"]
    names = packages()
    for name in names:
        parts += texts(name)
    TARGET.write_text("\n\n".join(parts), "utf-8")
    print(f"{len(names)} packages:", ", ".join(names))


if __name__ == "__main__":
    main()

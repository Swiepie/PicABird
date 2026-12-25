"""The styling: Standard or Light table, with your own colours and text sizes, as CSS at the top of every page."""
import json
import re
import sqlite3

from .db import set_setting, setting
from .language import tr

COLOURS = {
    "accent": "Main colour",
    "second": "Hearts and strong suggestions",
    "marker": "Points on the map",
    "background": "Background",
    "surface": "Panels",
    "sidebar": "Sidebar",
    "text": "Text",
    "muted": "Secondary text",
    "fill": "Buttons",
    "field": "Text fields",
    "line": "Lines",
    "tint": "Background of a strong suggestion",
    "hover": "Background of another suggestion",
    "danger": "Errors and deleting",
}
# Follow other colours by themselves: so many per cent of the first over the second. Same as static/base.css.
MIXED = {"muted": ("text", 68), "line": ("text", 14), "fill": ("text", 11), "hover": ("text", 6),
         "field": ("text", 1), "tint": ("accent", 16)}
OVER = "surface"
MODES = ("light", "dark")
SIZES = {"text-size": "All text", "title-size": "Titles", "small-size": "Small text"}
SMALLEST, LARGEST = 80, 150      # per cent
READABLE = 4.5                   # the usual lower limit for the contrast of text

PLAIN = "standard"
LIGHT_TABLE = "lighttable"
STYLES = {PLAIN: "Standard", LIGHT_TABLE: "Light table"}
FIELDS = {PLAIN: "plain", LIGHT_TABLE: "preset"}     # where the chosen set of that style is kept


def _row(names: str, values: str) -> dict[str, str]:
    return dict(zip(names.split(), values.split(), strict=True))


# The standard styling, same as static/base.css. What is missing gets mixed.
_BASE = "accent marker text background surface sidebar danger"
_ALL = "accent second marker background surface sidebar text muted fill field line tint hover danger"
SCHEMES = {
    PLAIN: {
        "light": _row(_BASE, "#1b6e4a #1b6e4a #1d1d1f #f5f5f7 #ffffff #ebebee #c0271d"),
        "dark": _row(_BASE, "#56c98d #277a53 #f5f5f7 #161617 #232325 #1e1e20 #ff7a70"),
    },
    "blue": {
        "light": _row(_ALL, "#0a559f #0a559f #0a559f #e7e7e7 #f6f6f6 #d9d9d9 #1c1c1c "
                            "#555555 #dcdcdc #ffffff #c8c8c8 #cfe1f4 #ebebeb #b3231a"),
        "dark": _row(_ALL, "#5aa9ff #5aa9ff #5aa9ff #262626 #303030 #1c1c1c #e8e8e8 "
                           "#a9a9a9 #3d3d3d #1c1c1c #444444 #24384f #383838 #ff8a80"),
    },
    "midnight": {
        "light": _row(_ALL, "#9a4300 #9a4300 #9a4300 #e2e8f2 #f4f7fc #cdd8e9 #152033 "
                            "#4b586d #d5dfee #ffffff #bccadf #fbdcbf #e7edf7 #b3231a"),
        "dark": _row(_ALL, "#ff9f45 #ff9f45 #ff9f45 #182233 #212e43 #101826 #e8e8e8 "
                           "#a3b1c6 #2d3d57 #101826 #374a68 #4d3b2c #283750 #ff8a80"),
    },
    "purple": {
        "light": _row(_ALL, "#6a3fb5 #7d5700 #6a3fb5 #ebe5f4 #f9f6fd #dacfea #221733 "
                            "#5c4f70 #e0d6ee #ffffff #cbbde0 #f7e6ae #efe9f7 #b3231a"),
        "dark": _row(_ALL, "#c3a1ff #ffd25e #c3a1ff #251d33 #302642 #1a1425 #e8e8e8 "
                           "#b5a9c8 #413457 #1a1425 #4e4068 #51452f #392e4e #ff8a80"),
    },
    "forest": {
        "light": _row(_ALL, "#3b6400 #3b6400 #3b6400 #e3ebe6 #f5f9f6 #cedbd3 #14211b "
                            "#4a5b52 #d6e2da #ffffff #bccdc3 #d9ecaa #e9f0eb #b3231a"),
        "dark": _row(_ALL, "#c5e354 #c5e354 #c5e354 #1c2a24 #263730 #131d19 #e8e8e8 "
                           "#a5b8ae #334a40 #131d19 #3f594e #3f5227 #2d4138 #ff8a80"),
    },
}
NAMES = {PLAIN: "Green", "blue": "Blue", "midnight": "Midnight blue with orange", "purple": "Purple with yellow",
         "forest": "Forest green with lime"}
# The sets that belong to a style; your own sets can be chosen with every style.
PRESETS = {PLAIN: [PLAIN], LIGHT_TABLE: ["blue", "midnight", "purple", "forest"]}
LONGEST = 40                     # letters in the name of a set of your own


def _mix(top: str, percent: int, under: str) -> str:
    """Like color-mix in srgb."""
    pairs = ((int(top[i:i + 2], 16), int(under[i:i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{int((a * percent + b * (100 - percent)) / 100 + 0.5):02x}" for a, b in pairs)


def colours(usual: dict[str, str], own: dict[str, str]) -> dict[str, str]:
    """All colours. What you did not choose yourself follows the colours it depends on."""
    result = {**usual, **own}
    if "second" not in own and usual.get("second", usual["accent"]) == usual["accent"]:
        result["second"] = result["accent"]
    for name, (top, percent) in MIXED.items():
        changed = any(result[source] != usual[source] for source in (top, OVER))
        if name not in own and (changed or name not in usual):
            result[name] = _mix(result[top], percent, result[OVER])
    return {name: result[name] for name in COLOURS}


def _real(given, mode: str) -> dict[str, str]:
    """Only real colours of known parts."""
    chosen = given.get(mode) if isinstance(given, dict) else None
    chosen = chosen if isinstance(chosen, dict) else {}
    return {name: chosen[name].lower() for name in COLOURS
            if isinstance(chosen.get(name), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", chosen[name])}


def _own(given, usual: dict) -> dict:
    """What differs from the original colours."""
    return {mode: {name: value for name, value in _real(given, mode).items()
                   if name in MIXED or value != usual[mode].get(name)} for mode in MODES}


def clean_saved(given) -> dict[str, dict]:
    """Your own sets: per number a name and all colours, in light and dark."""
    result = {}
    for key, row in given.items() if isinstance(given, dict) else ():
        if not re.fullmatch(r"own-\d{1,6}", key) or not isinstance(row, dict) or not isinstance(row.get("name"), str):
            continue
        name, both = clean_name(row["name"]), {mode: _real(row, mode) for mode in MODES}
        if name and all(len(both[mode]) == len(COLOURS) for mode in MODES):
            result[key] = {"name": name, **both}
    return result


def clean_name(name: str) -> str:
    return " ".join(name.split())[:LONGEST].strip()


def clean(data) -> dict:
    """The choice, with only your own colours per set."""
    data = data if isinstance(data, dict) else {}
    own = data.get("own")
    if not isinstance(own, dict):
        # There used to be one styling, with the colours directly in it.
        own = {PLAIN: data}
    given = data.get("sizes")
    sizes = {}
    for name in SIZES:
        value = given.get(name) if isinstance(given, dict) else None
        sizes[name] = value if type(value) is int and SMALLEST <= value <= LARGEST else 100
    saved = clean_saved(data.get("saved"))
    result = {"style": data.get("style") if data.get("style") in list(STYLES) else PLAIN, "saved": saved,
              "own": {scheme: _own(own.get(scheme), usual) for scheme, usual in {**SCHEMES, **saved}.items()},
              "sizes": sizes}
    # The chosen set per style.
    for style, field in FIELDS.items():
        allowed = [*PRESETS[style], *saved]
        result[field] = data.get(field) if data.get(field) in allowed else allowed[0]
    return result


def scheme(looks: dict) -> str:
    """Which set of colours applies now."""
    return looks[FIELDS[looks["style"]]]


def choices(looks: dict) -> list[tuple[str, str, dict[str, str]]]:
    """The sets for this style: number, name and the dark colours."""
    names = {**{key: tr(NAMES[key]) for key in PRESETS[looks["style"]]},
             **{key: row["name"] for key, row in looks["saved"].items()}}
    return [(key, name, of(looks, key)["dark"]) for key, name in names.items()]


def of(looks: dict, scheme: str) -> dict:
    """The colours of a set, per mode."""
    usual = looks["saved"].get(scheme) or SCHEMES[scheme]
    return {mode: colours(usual[mode], looks["own"][scheme][mode]) for mode in MODES}


def shown(looks: dict) -> dict:
    return of(looks, scheme(looks))


def keep(looks: dict, name: str, colours: dict) -> str:
    """Saves colours as a set of your own. If the name already exists, that set gets these colours."""
    saved = looks["saved"]
    key = next((key for key, row in saved.items() if row["name"].casefold() == name.casefold()), None)
    key = key or f"own-{max((int(key.split('-')[1]) for key in saved), default=0) + 1}"
    saved[key] = {"name": name, **colours}
    looks["own"][key] = {}
    return key


def load(db: sqlite3.Connection) -> dict:
    return clean(json.loads(setting(db, "looks", "{}")))


def save(db: sqlite3.Connection, data) -> dict:
    looks = clean(data)
    set_setting(db, "looks", json.dumps(looks))
    db.commit()
    return looks


def _brightness(colour: str) -> float:
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(a: str, b: str) -> float:
    low, high = sorted((_brightness(a), _brightness(b)))
    return (high + 0.05) / (low + 0.05)


def _text_on(colour: str) -> str:
    return max("#ffffff", "#0c1a13", key=lambda text: contrast(text, colour))


def css(looks: dict) -> str:
    """For the standard styling only what differs. Text on a coloured area becomes light or dark by itself."""
    now = scheme(looks)
    blocks = []
    for mode in MODES:
        chosen = looks["own"][now][mode] if now == PLAIN else shown(looks)[mode]
        lines = []
        for name, value in chosen.items():
            lines.append(f"--{name}:{value}")
            if name in ("accent", "second", "marker"):
                lines.append(f"--on-{name}:{_text_on(value)}")
        if lines:
            blocks.append(f':root[data-theme="{mode}"]{{{";".join(lines)}}}')
    sizes = [f"--{name}:{value / 100}" for name, value in looks["sizes"].items() if value != 100]
    if sizes:
        blocks.append(f":root{{{';'.join(sizes)}}}")
    return "".join(blocks)


def warnings(looks: dict) -> dict[str, str]:
    """Per mode: which text becomes hard to read?"""
    result = {}
    for mode, now in shown(looks).items():
        behind = {"text": ("background", OVER, "sidebar", "fill", "field", "tint", "hover"),
                  "muted": ("background", OVER), "accent": ("background", OVER), "second": (OVER,)}
        hard = [tr(COLOURS[name]).lower() for name, backs in behind.items()
                if any(contrast(now[name], now[back]) < READABLE for back in backs)
                and not (name == "second" and now["second"] == now["accent"])]
        result[mode] = tr("Hard to read: {parts}. Choose more difference with the background.",
                          parts=", ".join(hard)) if hard else ""
    return result

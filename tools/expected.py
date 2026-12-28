"""Writes model/expected.json: where each species of Birder is in the answer of the BirdNET Geomodel.

Only needed when one of the two models changes. LABELS has the names, in the order of the answer.
"""
import json

from picabird.names import spellings

from .get_model import EXPECTED_COMMIT, PLACES, SPECIES, fetch

LABELS = f"https://raw.githubusercontent.com/birdnet-team/geomodel/{EXPECTED_COMMIT}/docs/demo/labels.txt"
# The Geomodel follows another list of names, and counts the last two together with a relative.
OTHER_NAMES = {
    "Troglodytes troglodytes": "Nannus troglodytes", "Emberiza melanocephala": "Melophus melanocephalus",
    "Emberiza bruniceps": "Melophus bruniceps", "Emberiza sahari": "Fringillaria sahari",
    "Emberiza striolata": "Fringillaria striolata", "Emberiza schoeniclus": "Schoeniclus schoeniclus",
    "Emberiza rutila": "Schoeniclus rutilus", "Emberiza pusilla": "Schoeniclus pusillus",
    "Emberiza pallasi": "Schoeniclus pallasi", "Emberiza rustica": "Schoeniclus rusticus",
    "Emberiza aureola": "Schoeniclus aureolus", "Emberiza chrysophrys": "Schoeniclus chrysophrys",
    "Acanthis hornemanni": "Acanthis flammea", "Puffinus mauretanicus": "Puffinus yelkouan",
}


def main() -> None:
    lines = fetch(LABELS).decode("utf-8").splitlines()
    places = {line.split("\t")[1]: number for number, line in enumerate(lines)}
    found = {}
    for _, name in json.loads(SPECIES.read_text("utf-8")):
        known = next((each for each in (*spellings(name), OTHER_NAMES.get(name)) if each in places), None)
        if known:
            found[name] = places[known]
        elif name:
            print("not in the Geomodel:", name)
    PLACES.write_text(json.dumps(found, indent=0) + "\n", "utf-8")


if __name__ == "__main__":
    main()

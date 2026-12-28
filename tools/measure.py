"""Measures how good recognition is on recent photos of Belgian and Dutch birds.

The photos come from iNaturalist and are from after the release of the model, so the model does not know them.
A few photos are in there twice, under two species; the model can get at most one of those right.
"""
import collections
import io
import json
import sys
import time
import urllib.request

import numpy as np

from picabird import expected, match, recognise

SPECIES = """Turdus merula;Turdus philomelos;Turdus iliacus;Turdus pilaris;Erithacus rubecula;Parus major
Cyanistes caeruleus;Periparus ater;Poecile montanus;Poecile palustris;Aegithalos caudatus;Sitta europaea;Certhia brachydactyla
Troglodytes troglodytes;Passer domesticus;Passer montanus;Fringilla coelebs;Fringilla montifringilla;Chloris chloris
Carduelis carduelis;Spinus spinus;Linaria cannabina;Pyrrhula pyrrhula;Emberiza citrinella;Emberiza schoeniclus
Coloeus monedula;Corvus corone;Pica pica;Garrulus glandarius;Sturnus vulgaris;Columba palumbus;Streptopelia decaocto
Buteo buteo;Falco tinnunculus;Accipiter nisus;Circus aeruginosus;Dendrocopos major;Picus viridis;Alcedo atthis
Anas platyrhynchos;Anas crecca;Mareca strepera;Mareca penelope;Spatula clypeata;Aythya fuligula;Aythya ferina
Tadorna tadorna;Anser anser;Anser albifrons;Branta canadensis;Branta leucopsis;Alopochen aegyptiaca;Cygnus olor
Ardea cinerea;Ardea alba;Egretta garzetta;Ciconia ciconia;Platalea leucorodia;Phalacrocorax carbo;Podiceps cristatus
Tachybaptus ruficollis;Fulica atra;Gallinula chloropus;Vanellus vanellus;Haematopus ostralegus;Limosa limosa
Numenius arquata;Tringa totanus;Gallinago gallinago;Calidris alpina;Chroicocephalus ridibundus;Larus argentatus
Larus fuscus;Larus canus;Motacilla alba;Motacilla cinerea;Motacilla flava;Anthus pratensis;Alauda arvensis
Hirundo rustica;Phylloscopus collybita;Phylloscopus trochilus;Sylvia atricapilla;Saxicola rubicola
Phoenicurus phoenicurus;Phoenicurus ochruros;Oenanthe oenanthe;Regulus regulus;Regulus ignicapilla"""
PER_SPECIES = 8


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "picabird/1.0"})
    for wait in (2, 10, 30, None):  # with hundreds of downloads, one of them sometimes gets no answer
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def main() -> None:
    names = SPECIES.replace("\n", ";").split(";")
    numbers = [recognise.find(name) for name in names]
    print("not found in the model:", [n for n, i in zip(names, numbers) if i is None])
    score, wrong = collections.Counter(), []
    timing = 0.0
    for name, number in zip(names, numbers):
        if number is None:
            continue
        query = name.replace(" ", "+")
        found = json.loads(get(
            f"https://api.inaturalist.org/v1/observations?taxon_name={query}&place_id=7008,7506&quality_grade=research"
            f"&photos=true&photo_license=cc0,cc-by,cc-by-nc&created_d1=2026-09-01&per_page={PER_SPECIES}"))["results"]
        for observation in found:
            raw = get(observation["photos"][0]["url"].replace("square", "original"))
            start = time.time()
            embedding, bird = recognise.embed(io.BytesIO(raw))
            timing += time.time() - start
            views = np.frombuffer(embedding, "float16").reshape(3 if bird else 2, -1)
            score["photos"] += 1
            score["bird found"] += bool(bird)
            for view, blob in (("as in the app", embedding), ("without finding the bird", views[:2].tobytes())):
                chances = recognise.probabilities([blob])
                if view == "as in the app" and observation.get("location") and observation["observed_on"]:
                    place = tuple(map(float, observation["location"].split(",")))
                    here = match.Here(expected.scores(place, observation["observed_on"]), 100, True)
                    fits = np.array([here.fits(i) for i in range(len(chances))])
                    score["with place and season: first of all species"] += (chances * fits).argmax() == number
                order = np.argsort(-chances)
                known = sorted((i for i in numbers if i is not None), key=lambda i: -chances[i])
                score[f"{view}: first of all species"] += order[0] == number
                score[f"{view}: first of these {len(names)}"] += known[0] == number
                score[f"{view}: in the first three of these {len(names)}"] += number in known[:3]
                if view == "as in the app" and known[0] != number:
                    wrong.append(f"{name} -> {recognise.label(known[0], in_dutch=False)[1]} ({chances[known[0]]:.2f})")
                if view == "as in the app" and chances[known[0]] >= 0.6:
                    score["sure (0.6 or more)"] += 1
                    score["sure and correct"] += known[0] == number
        time.sleep(1)
    total = score["photos"]
    print(f"{total} photos, {timing / max(total, 1):.2f} seconds per photo")
    for key, value in sorted(score.items()):
        print(f"{key}: {value} ({value / total:.0%})")
    print("error:", *wrong, sep="\n  ")
    sys.exit(total < 100)


if __name__ == "__main__":
    main()

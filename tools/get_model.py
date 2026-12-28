"""Fetches the three models and puts them in picabird/model. Needed once.

One finds the bird, one recognises it, and one knows which birds you can expect at a place and time of year.

Birder publishes the weights as a 346 MB PyTorch file. Here we turn that directly into the compact
90 MB version, without needing PyTorch. How the network itself is built is described in tools/model.
"""
import hashlib
import io
import json
import pickle
import shutil
import sys
import urllib.request
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np

COMMIT = "04624a2fbbb5a50346ef553dc1b65dcfe707692c"
NAME = "rope_vit_reg4_b14_capi-intermediate-eu-common"
URL = f"https://huggingface.co/birder-project/{NAME}/resolve/{COMMIT}/{NAME}.pt"
# Fixed checksums: this way the model cannot change unnoticed.
SOURCE_SHA = "5f9529dbb354ac755ee7c584fdc9227f469233ca35a09998ddf57afa54199e44"
WEIGHTS_SHA = "e8229cd775d12093d07df356dfafa5ca7f6eb2e67eff0435ece78249860b7d77"

FOLDER = Path(__file__).parent.parent / "picabird" / "model"
HERE = Path(__file__).parent / "model"
SKELETON, RECIPE, SPECIES = HERE / "birder.onnx", HERE / "recipe.json", HERE / "species.json"
PLACES = HERE / "expected.json"  # which species is where in the answer of the third model, see expected.py in this folder
WEIGHTS = "birder.data"
# This model finds the bird in the photo, see picabird/spot.py. It is already compact.
SPOT_URL = ("https://huggingface.co/onnx-community/rfdetr_nano-ONNX/resolve/eae21cee0687a91bcf9fa071605c48d7705d2d91/"
            "onnx/model_quantized.onnx")
SPOT_SHA = "2981aa0a57781c0f1a5be171c3fded504c38fe8611326bc5e3d0f8a2e9a57085"
SPOT = "spot.onnx"
# This model knows which birds you can expect, see picabird/expected.py: BirdNET Geomodel 4.1, with weights of 8 bits.
EXPECTED_COMMIT = "cdee934be1af645f732495012d179d82a596d726"
EXPECTED_URL = f"https://raw.githubusercontent.com/birdnet-team/geomodel/{EXPECTED_COMMIT}/docs/demo/geomodel_int8.onnx"
EXPECTED_SHA = "f91afbdb6438576e481912fab243121d1516199a22c4dca9a5eb3da4f2d85887"
EXPECTED = "expected.onnx"


class Reader(pickle.Unpickler):
    """Reads the tables from a PyTorch file, and allows nothing else."""

    def __init__(self, archive: zipfile.ZipFile):
        self.archive = archive
        self.root = next(name for name in archive.namelist() if name.endswith("/data.pkl"))[:-len("data.pkl")]
        super().__init__(io.BytesIO(archive.read(self.root + "data.pkl")))

    def find_class(self, module, name):
        if (module, name) == ("collections", "OrderedDict"):
            return OrderedDict
        if (module, name) == ("torch._utils", "_rebuild_tensor_v2"):
            return self.table
        if (module, name) == ("torch", "FloatStorage"):
            return "<f4"
        raise pickle.UnpicklingError(f"Unexpected part in the model: {module}.{name}")

    def persistent_load(self, reference):
        _, kind, key, *_ = reference
        return np.frombuffer(self.archive.read(f"{self.root}data/{key}"), kind)

    @staticmethod
    def table(storage, offset, shape, strides, *_):
        rows = np.lib.stride_tricks.as_strided(storage[offset:], shape, [4 * step for step in strides])
        return np.ascontiguousarray(rows)


def compact(table: np.ndarray, way: str) -> np.ndarray:
    """"plain" leaves the table as it is. Otherwise a scale per column, and integers from -127 to 127."""
    if way == "plain":
        return table
    table = table.T
    scale = np.abs(table).max(axis=0) / np.float32(127)
    if way == "scale":
        return scale
    return np.ascontiguousarray(np.clip(np.rint(table / scale), -127, 127).astype("int8"))


def lay_out(sizes: list[int]) -> tuple[list[int], int]:
    """Where every table starts, always at a multiple of 64, and how large the file becomes."""
    places, end = [], 0
    for size in sizes:
        places.append(end)
        end += -(-size // 64) * 64
    return places, end


def build(content: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        state = Reader(archive).load()["state"]
    tables = [compact(state[name], way) for name, way in json.loads(RECIPE.read_text("utf-8"))]
    places, size = lay_out([table.nbytes for table in tables])
    result = bytearray(size)
    for table, place in zip(tables, places):
        result[place:place + table.nbytes] = table.tobytes()
    return bytes(result)


def check(content: bytes, expected: str) -> bytes:
    found = hashlib.sha256(content).hexdigest()
    if found != expected:
        sys.exit(f"This is not the expected model (sha256 {found}).")
    return content


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def main() -> None:
    weights = FOLDER / WEIGHTS
    if not weights.is_file():
        print("Fetching the model for bird recognition, 346 MB. This can take a while...", flush=True)
        content = check(build(check(fetch(URL), SOURCE_SHA)), WEIGHTS_SHA)
        # A previous version had another model.
        shutil.rmtree(FOLDER, ignore_errors=True)
        FOLDER.mkdir(parents=True)
        weights.write_bytes(content)
    for source in (SKELETON, SPECIES, PLACES):
        shutil.copy(source, FOLDER / source.name)
    if not (FOLDER / SPOT).is_file():
        print("Fetching the model that finds the bird in a photo, 29 MB...", flush=True)
        (FOLDER / SPOT).write_bytes(check(fetch(SPOT_URL), SPOT_SHA))
    if not (FOLDER / EXPECTED).is_file():
        print("Fetching the model that knows which birds you can expect, 10 MB...", flush=True)
        (FOLDER / EXPECTED).write_bytes(check(fetch(EXPECTED_URL), EXPECTED_SHA))


if __name__ == "__main__":
    main()

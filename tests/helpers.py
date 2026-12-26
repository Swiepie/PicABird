"""Made-up data and drawn photos for the tests."""
import io
import os
import random
import struct
from datetime import datetime

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from picabird import scan

HEAD = "id,date,time,species name,scientific name,family,species type,species group,number,location,lat,lng,notes,link\n"
CSV = HEAD + """1,2025-03-02,09:15:00,Merel,Turdus merula,Lijsters,soort,Vogels,2,Testbos,51,4,,https://waarnemingen.be/observation/1/
2,2025-03-02,11:00:00,Wintertaling ssp crecca,Anas crecca crecca,Eenden,ondersoort,Vogels,1,Plas,51,4,"een, twee",https://waarnemingen.be/observation/2/
3,2025-03-02,09:15:00,Ree,Capreolus capreolus,,soort,Zoogdieren,1,Bos,51,4,,https://waarnemingen.be/observation/3/
4,2025-05-01,,Buizerd,Buteo buteo,Havikachtigen,soort,Vogels,1,Veld,51,4,,https://waarnemingen.be/observation/4/
"""
KML = """<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><description><![CDATA[
<a href="https://waarnemingen.be/observation/1/">x</a> <a href="https://waarnemingen.be/photos/501/">1</a>]]></description></Placemark>
</Document></kml>"""


def scene(seed, size=(1800, 1200)):
    rng = random.Random(seed)
    image = Image.new("RGB", (180, 120), tuple(rng.randrange(60, 200) for _ in range(3)))
    draw = ImageDraw.Draw(image)
    for _ in range(25):
        x, y, r = rng.randrange(180), rng.randrange(120), rng.randrange(8, 35)
        draw.ellipse([x - r, y - r, x + r, y + r], fill=tuple(rng.randrange(256) for _ in range(3)))
    return image.resize(size).filter(ImageFilter.GaussianBlur(3))


def save(image, path, taken=None, quality=92, orientation=None):
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[0x9003] = datetime.fromisoformat(taken).strftime("%Y:%m:%d %H:%M:%S")
    if orientation:
        exif[0x0112] = orientation
    image.save(path, "JPEG", quality=quality, exif=exif)


def save_raw(image, path, taken="2025-03-02T09:16:00", orientation=1, preview=None):
    """A real, small RAW file (DNG): one colour per pixel, and possibly a JPG inside like cameras do."""
    pixels = np.asarray(image.convert("RGB")).astype("<u2") * 200
    mosaic = pixels[:, :, 1].copy()
    mosaic[::2, ::2], mosaic[1::2, 1::2] = pixels[::2, ::2, 0], pixels[1::2, 1::2, 2]
    inside = io.BytesIO()
    if preview:
        image.resize(preview).save(inside, "JPEG", quality=92)
    when = datetime.fromisoformat(taken).strftime("%Y:%m:%d %H:%M:%S").encode() + b"\0"
    strip, body = mosaic.tobytes(), bytearray()

    def table(start, tags):
        """One list of properties, with the longer values after it."""
        out, extra = struct.pack("<H", len(tags)), b""
        after = start + 2 + 12 * len(tags) + 4
        for tag, (kind, values) in sorted(tags.items()):
            data = values if isinstance(values, bytes) else struct.pack("<" + {3: "H", 4: "I", 5: "I", 10: "i"}[kind] * len(values), *values)
            count = len(data) // {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 10: 8}[kind]
            if len(data) > 4:
                data, extra = struct.pack("<I", after + len(extra)), extra + data + b"\0" * (len(data) % 2)
            out += struct.pack("<HHI", tag, kind, count) + data.ljust(4, b"\0")
        return out + b"\0\0\0\0" + extra

    def add(content):
        place = 8 + len(body)
        body.extend(content + b"\0" * (len(content) % 2))
        return place
    small = add(inside.getvalue())
    pixels_at = add(strip)
    main = {0x00FE: (4, [0]), 0x0100: (4, [image.width]), 0x0101: (4, [image.height]), 0x0102: (3, [16]), 0x0103: (3, [1]),
            0x0106: (3, [32803]), 0x010F: (2, b"Drawn\0"), 0x0110: (2, b"Drawn\0"), 0x0111: (4, [pixels_at]),
            0x0112: (3, [orientation]), 0x0115: (3, [1]), 0x0116: (4, [image.height]), 0x0117: (4, [len(strip)]),
            0x0132: (2, when), 0x828D: (3, [2, 2]), 0x828E: (1, bytes([0, 1, 1, 2])), 0xC612: (1, bytes([1, 4, 0, 0])),
            0xC614: (2, b"Drawn\0"), 0xC61D: (4, [51000]), 0xC628: (5, [1, 1] * 3),
            0xC621: (10, [v for n in (1, 0, 0, 0, 1, 0, 0, 0, 1) for v in (n, 1)])}
    exif = add(table(8 + len(body), {0x9003: (2, when)}))
    main[0x8769] = (4, [exif])
    if preview:
        main[0x014A] = (4, [add(table(8 + len(body), {
            0x00FE: (4, [1]), 0x0100: (4, [preview[0]]), 0x0101: (4, [preview[1]]), 0x0102: (3, [8, 8, 8]), 0x0103: (3, [7]),
            0x0106: (3, [6]), 0x0111: (4, [small]), 0x0115: (3, [3]), 0x0116: (4, [preview[1]]),
            0x0117: (4, [len(inside.getvalue())])}))])
    first = 8 + len(body)
    with open(path, "wb") as file:
        file.write(b"II*\0" + struct.pack("<I", first) + bytes(body) + table(first, main))


def load(client):
    return client.post("/data/export", data={"csv": (io.BytesIO(CSV.encode("utf-8-sig")), "a.csv"),
                                                 "kml": (io.BytesIO(KML.encode()), "a.kml")}, follow_redirects=True)


def read(db, data, photos):
    db.execute("INSERT OR IGNORE INTO folders VALUES (?)", [str(photos)])
    db.commit()
    return scan.scan(db, data, [str(photos)], lambda *_: None)


def photo(db, name):
    return db.execute("SELECT * FROM photos WHERE path LIKE ?", [f"%{name.replace('/', os.sep)}"]).fetchone()

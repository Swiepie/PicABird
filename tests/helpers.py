"""Made-up data and drawn photos for the tests."""
import io
import os
import random
from datetime import datetime

from PIL import Image, ImageDraw, ImageFilter

from pickabird import scan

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


def load(client):
    return client.post("/data/export", data={"csv": (io.BytesIO(CSV.encode("utf-8-sig")), "a.csv"),
                                                 "kml": (io.BytesIO(KML.encode()), "a.kml")}, follow_redirects=True)


def read(db, data, photos):
    db.execute("INSERT OR IGNORE INTO folders VALUES (?)", [str(photos)])
    db.commit()
    return scan.scan(db, data, [str(photos)], lambda *_: None)


def photo(db, name):
    return db.execute("SELECT * FROM photos WHERE path LIKE ?", [f"%{name.replace('/', os.sep)}"]).fetchone()

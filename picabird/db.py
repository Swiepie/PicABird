"""The database: one SQLite file in the data folder.

The window needs this before the rest of the app is there, so what only old databases need is imported at that spot.
"""
import json
import os
import sqlite3
from pathlib import Path

from . import legacy

VERSION = 14

SCHEMA = """
CREATE TABLE IF NOT EXISTS species (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,          -- scientific name
    name TEXT NOT NULL,
    family TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,              -- 'export' or 'hand'
    main_photo INTEGER REFERENCES photos(id) ON DELETE SET NULL,          -- the main photo you chose, one of these
    main_online INTEGER REFERENCES online_photos(id) ON DELETE SET NULL,  -- two; both empty: the app picks, see COVER
    main_frame TEXT                    -- the part of that main photo you see in Species, as x,y,w,h, or empty
);
CREATE TABLE IF NOT EXISTS sightings (
    id INTEGER PRIMARY KEY,
    ext_id INTEGER UNIQUE,             -- id on waarnemingen.be, empty if entered by hand
    species_id INTEGER NOT NULL REFERENCES species(id),
    day TEXT NOT NULL,                 -- YYYY-MM-DD
    time TEXT NOT NULL DEFAULT '',     -- HH:MM or empty
    count INTEGER NOT NULL DEFAULT 1,
    place TEXT NOT NULL DEFAULT '',
    lat REAL, lng REAL,
    notes TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS sightings_day ON sightings(day);
CREATE INDEX IF NOT EXISTS sightings_species ON sightings(species_id);
CREATE TABLE IF NOT EXISTS online_photos (
    id INTEGER PRIMARY KEY,            -- photo number on waarnemingen.be
    sighting_id INTEGER NOT NULL REFERENCES sightings(id) ON DELETE CASCADE,
    link TEXT NOT NULL,
    hash TEXT, look BLOB,              -- empty until the photo has been downloaded
    heart INTEGER NOT NULL DEFAULT 0,
    removed INTEGER NOT NULL DEFAULT 0 -- deleted by you: no longer show or download
);
CREATE INDEX IF NOT EXISTS online_sighting ON online_photos(sighting_id);
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY,
    sha TEXT NOT NULL UNIQUE,          -- recognises a photo even after moving
    path TEXT NOT NULL,                -- empty if the file has not been found yet
    orig_path TEXT,                    -- where the photo was before the app moved it
    mtime REAL NOT NULL, size INTEGER NOT NULL,
    missing INTEGER NOT NULL DEFAULT 0,
    taken TEXT, day TEXT,              -- according to the camera, empty if unknown
    width INTEGER NOT NULL, height INTEGER NOT NULL,
    hash TEXT NOT NULL, look BLOB NOT NULL,
    embedding BLOB,                    -- from bird recognition, empty until it has looked
    area TEXT,                         -- the box you drew around the bird as {x, y, w, h}, or empty
    bird TEXT,                         -- where the app found the bird itself; '' is nowhere, NULL is not looked yet
    sharp REAL,                        -- sharpness, empty until measured
    doubt INTEGER NOT NULL DEFAULT 0,  -- unticked in the sure suggestions
    species_id INTEGER REFERENCES species(id),
    sighting_id INTEGER REFERENCES sightings(id) ON DELETE SET NULL,
    online_id INTEGER REFERENCES online_photos(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'new',  -- new, auto, confirmed, skipped, aside
    good INTEGER NOT NULL DEFAULT 0,
    heart INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    settled INTEGER NOT NULL DEFAULT 0,  -- already chosen in Clean up: 1 duplicates, 2 many of the same bird
    trashed TEXT,                      -- where the file was when you moved it to the bin
    lat REAL, lng REAL,                -- according to the camera, see places.py
    place_sha TEXT,                    -- the sha of the file we read the place from
    location TEXT,                     -- you chose lat and lng yourself: the name you gave it, or ''; NULL is not chosen
    approved TEXT                      -- the scientific name you said is right, see mistakes.py
);
CREATE INDEX IF NOT EXISTS photos_day ON photos(day);
CREATE INDEX IF NOT EXISTS photos_path ON photos(path);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,                -- what happened
    photos TEXT NOT NULL,              -- how the photos were before, as JSON
    species_id INTEGER,                -- a species that was added especially for it
    moves TEXT                         -- for a trip: which files went where, see trips.py
);
CREATE TABLE IF NOT EXISTS raw_files (  -- RAW files that belong to a photo, so we look at them only once
    path TEXT PRIMARY KEY,
    mtime REAL NOT NULL, size INTEGER NOT NULL,
    photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE, -- empty if the photo is right next to it
    orig_path TEXT                     -- where the RAW file was before the app moved it along with its photo
);
CREATE TABLE IF NOT EXISTS folders (path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# A number never comes back: the window remembers images by number, and undo finds a trip by its number.
TRIPS = """
CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    busy TEXT,                         -- what is being moved; stays if the app stops halfway
    finished INTEGER NOT NULL DEFAULT 0,  -- then it is an album: the photos you kept
    name TEXT NOT NULL DEFAULT ''      -- the name you gave it, empty: that of the folder
);
CREATE TABLE IF NOT EXISTS trip_photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    name TEXT NOT NULL,                -- the path within the trip, without the folder of your choice
    place TEXT NOT NULL,               -- open, keep or drop: which of the folders it is in
    mtime REAL NOT NULL, size INTEGER NOT NULL,
    taken TEXT, day TEXT, width INTEGER, height INTEGER,
    hash TEXT, look BLOB,              -- empty until the photo has been looked at
    bird TEXT, sharp REAL,             -- as in photos
    heart INTEGER NOT NULL DEFAULT 0,
    location TEXT, lat REAL, lng REAL  -- only if you chose it, as in photos
);
CREATE INDEX IF NOT EXISTS trip_photos_trip ON trip_photos(trip_id);
"""

# Again at every start, so they always match the tables.
VIEWS = """
DROP VIEW IF EXISTS kept;
CREATE VIEW kept AS SELECT * FROM photos WHERE trashed IS NULL AND status != 'aside';
DROP VIEW IF EXISTS only_online;  -- not found on the computer
CREATE VIEW only_online AS SELECT * FROM online_photos WHERE removed = 0
    AND id NOT IN (SELECT online_id FROM photos WHERE online_id IS NOT NULL AND trashed IS NULL);
"""

# Only here, because older databases get some of these columns first. A photo is a large row with its recognition in it:
# with these, counting does not have to read all photos. The last three hold everything the question needs.
INDEXES = """
DROP INDEX IF EXISTS photos_species;  -- photos_cards does the same and more
CREATE INDEX IF NOT EXISTS photos_sighting ON photos(sighting_id);
CREATE INDEX IF NOT EXISTS photos_online ON photos(online_id, trashed);
CREATE INDEX IF NOT EXISTS photos_waiting ON photos(status, missing);
CREATE INDEX IF NOT EXISTS photos_cards ON photos(species_id, trashed, status, missing, good, heart, taken);
"""


_OWN = "SELECT 'p' || p.id FROM kept p WHERE p.species_id = s.id"
_ONLINE = ("SELECT 'o' || o.id FROM only_online o JOIN sightings g ON g.id = o.sighting_id "
           "WHERE g.species_id = s.id AND o.hash IS NOT NULL")
# The main photo of species s, as "p12" or "o501" like the hearts. First the one you chose, as long as it is a good photo of
# this bird; an online photo that has been found on the computer since is that photo. Otherwise the newest good one.
# Without any good photo the one you chose counts too: that is one you framed.
COVER = f"""COALESCE(
    ({_OWN} AND p.good AND p.id = s.main_photo),
    ({_OWN} AND p.good AND p.online_id = s.main_online),
    ({_ONLINE} AND o.id = s.main_online),
    ({_OWN} AND p.good ORDER BY p.missing, p.taken DESC LIMIT 1),
    ({_ONLINE} ORDER BY o.id DESC LIMIT 1),
    ({_OWN} AND p.id = s.main_photo),
    ({_OWN} ORDER BY p.missing, p.taken DESC LIMIT 1))"""


def data_dir() -> Path:
    """Outside the program folder, so a new version does not touch your data."""
    return Path(os.environ.get("PICABIRD_DATA") or legacy.inside(Path.home(), "PicABird-data"))


def connect(folder: Path, **options) -> sqlite3.Connection:
    db = sqlite3.connect(legacy.inside(folder, "picabird.sqlite"), timeout=30, **options)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def prepare(folder: Path) -> None:
    for name in ("thumbs", "online", "export", "trips"):
        (folder / name).mkdir(parents=True, exist_ok=True)
    for name in ("online-photos", "own-photos"):
        legacy.inside(folder, name).mkdir(exist_ok=True)
    db = connect(folder)
    db.execute("PRAGMA journal_mode = WAL")
    db.executescript(SCHEMA + TRIPS)
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version < 2:
        _add_column(db, "orig_path TEXT")
        _renew_colours(db, folder)
    if version < 3:
        _add_column(db, "embedding BLOB")
    if version < 4:
        _add_column(db, "area TEXT")
    if version < 5:
        _add_column(db, "sharp REAL")
        _add_column(db, "doubt INTEGER NOT NULL DEFAULT 0")
        _dutch_names(db)
    if version < 6:
        _add_column(db, "heart INTEGER NOT NULL DEFAULT 0")
        _add_column(db, "heart INTEGER NOT NULL DEFAULT 0", "online_photos")
    if version < 7:
        db.execute("UPDATE photos SET embedding = NULL")  # from the previous recognition model
    if version < 8:
        _add_column(db, "settled INTEGER NOT NULL DEFAULT 0")
        _add_column(db, "trashed TEXT")
        _add_column(db, "removed INTEGER NOT NULL DEFAULT 0", "online_photos")
        _add_column(db, "moves TEXT", "history")
    if version < 9:
        _new_trip_numbers(db, folder)
    if version < 10:
        looks = setting(db, "looks")
        if looks:
            set_setting(db, "looks", json.dumps(legacy.translate_looks(json.loads(looks))))
    # From before the app found the bird itself: then the sharpness was that of the middle of the photo.
    if _add_column(db, "bird TEXT"):
        db.execute("UPDATE photos SET sharp = NULL WHERE area IS NULL")
    if _add_column(db, "bird TEXT", "trip_photos"):
        db.execute("UPDATE trip_photos SET sharp = NULL")
    if version < 11:
        for column in ("lat REAL", "lng REAL", "place_sha TEXT"):
            _add_column(db, column)
    if version < 12:
        _add_column(db, "main_photo INTEGER REFERENCES photos(id) ON DELETE SET NULL", "species")
        _add_column(db, "main_online INTEGER REFERENCES online_photos(id) ON DELETE SET NULL", "species")
    if version < 13:
        _add_column(db, "finished INTEGER NOT NULL DEFAULT 0", "trips")
        _add_column(db, "name TEXT NOT NULL DEFAULT ''", "trips")
        _add_column(db, "heart INTEGER NOT NULL DEFAULT 0", "trip_photos")
    if version < 14:
        _add_column(db, "main_frame TEXT", "species")
    _add_column(db, "orig_path TEXT", "raw_files")
    _add_column(db, "approved TEXT")
    _add_column(db, "location TEXT")
    for column in ("location TEXT", "lat REAL", "lng REAL"):
        _add_column(db, column, "trip_photos")
    db.executescript(INDEXES + VIEWS)
    db.execute(f"PRAGMA user_version = {VERSION}")
    db.commit()
    db.close()


def _new_trip_numbers(db: sqlite3.Connection, folder: Path) -> None:
    """A new trip sometimes used to get the numbers of a removed one. The folders themselves say what is where."""
    db.executescript(f"""
        BEGIN;
        DROP TABLE trip_photos;
        ALTER TABLE trips RENAME TO old_trips;
        {TRIPS}
        INSERT INTO trips (id, path, busy) SELECT id, path, busy FROM old_trips;
        DROP TABLE old_trips;
        INSERT INTO sqlite_sequence VALUES ('trip_photos', 1000000);  -- far past all earlier numbers
        COMMIT;
    """)
    for thumb in (folder / "trips").glob("*.jpg"):
        thumb.unlink(missing_ok=True)


def _dutch_names(db: sqlite3.Connection) -> None:
    """Species that recognition used to add with an English name to a Dutch list."""
    from . import recognise
    from .names import dutch
    if not recognise.available():
        return
    for row in db.execute("SELECT id, key, name FROM species WHERE source = 'hand'").fetchall():
        name = dutch(row["key"])
        if name and row["name"] in recognise.english(row["key"]):
            db.execute("UPDATE species SET name = ? WHERE id = ?", [name, row["id"]])


def _add_column(db: sqlite3.Connection, column: str, table: str = "photos") -> bool:
    """True if the column was not there yet."""
    if column.split()[0] in [row["name"] for row in db.execute(f"PRAGMA table_info({table})")]:
        return False
    db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    return True


def _renew_colours(db: sqlite3.Connection, folder: Path) -> None:
    """Version 2 compares colours differently: recalculate them from the small images."""
    from PIL import Image

    from .images import look
    thumbs = [("photos", row["id"], folder / "thumbs" / f"{row['sha']}.jpg")
              for row in db.execute("SELECT id, sha FROM photos")]
    thumbs += [("online_photos", row["id"], folder / "online" / f"{row['id']}.jpg")
               for row in db.execute("SELECT id FROM online_photos WHERE look IS NOT NULL")]
    for table, row_id, path in thumbs:
        try:
            with Image.open(path) as image:
                colours = look(image.convert("RGB"))
        except OSError:
            colours = bytes(108)
        db.execute(f"UPDATE {table} SET look = ? WHERE id = ?", [colours, row_id])


def setting(db: sqlite3.Connection, key: str, default: str = "") -> str:
    row = db.execute("SELECT value FROM settings WHERE key = ?", [key]).fetchone()
    return row["value"] if row else default


def set_setting(db: sqlite3.Connection, key: str, value: str) -> None:
    db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", [key, value])

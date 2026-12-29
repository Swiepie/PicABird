<img src="docs/logo.webp" width="128" alt="The PicABird logo: a kingfisher on a branch">

# PicABird

Your own database of every bird you have seen, with your own photos. PicABird reads your sightings from
[waarnemingen.be](https://waarnemingen.be), [waarneming.nl](https://waarneming.nl) or
[Observation.org](https://observation.org), looks through the photos on your computer, and suggests which bird is in each one.

It is an ordinary app for Windows and Mac. Your photos, your database and the bird recognition all stay on your own computer.

![The Species page: a card with a photo for every bird you have seen](docs/species.webp)

*Bird photos in these pictures: © Siebe Haché, all rights reserved. The sightings, dates and places are made up.*

- **Suggests the bird**, from what it recognises in the photo, the colours, the time and what you saw that day.
- **Finds the originals** of the photos you put online, and links them to the right bird.
- **Cleans up**: shows nearly identical photos together, so you keep the best one.
- **Sorts a trip** straight from your camera into keep and reject, and makes an album of what you keep.
- **Shows your sightings** on a map, per location, in a table and in charts.

[Install](#install) · [Which photos](#which-photos) · [Getting started](#getting-started) · [Using it](#using-it) · [Your files](#your-files) ·
[How a suggestion is made](#how-a-suggestion-is-made) · [Credits and licences](#credits-and-licences) · [For developers](#for-developers)

## Install

Download the zip for your computer from [Releases](https://github.com/Swiepie/PicABird/releases/latest).

- **Windows**: unpack `PicABird-Windows.zip` and double-click `PicABird.exe`. If Windows warns you, choose **More info**
  and then **Run anyway**.
- **Mac** (Apple silicon, macOS 14 or newer): unpack `PicABird-Mac.zip` and double-click `PicABird`. If macOS blocks the
  app, go to **System Settings → Privacy & Security** and choose **Open Anyway**.

You get that warning because the app has no paid signature.

You can also run it from the source code, with Python 3.11 or newer: `start.bat` on Windows, `bash start.command` on a Mac.
The first time, this downloads the models for bird recognition (385 MB). With a very new Python version, bird recognition may not work
yet; the rest of the app does.

**Updating**: in **Settings**, under **Version**, click **Check for updates** and then **Update now**. The app downloads the new
version, closes, and opens again. Your data and photos stay. If it fails, you get the previous version back. **What is new** lists the
changes.

## Which photos

| Kind | Which files |
| --- | --- |
| Ordinary photos | JPG, TIFF |
| Phones, and some newer cameras | HEIC, HEIF, HIF, AVIF |
| RAW files | Canon (CR2, CR3, CRW), Nikon (NEF, NRW), Sony (ARW, SR2, SRF), Olympus and OM System (ORF, ORI), Fujifilm (RAF), Panasonic (RW2), Leica (RWL), Pentax (PEF), Samsung (SRW), Sigma (X3F), Hasselblad (3FR, FFF), Phase One (IIQ), GoPro (GPR), Adobe and phones (DNG), and some older kinds |
| Only if you add them yourself | PNG, WebP: in a photo folder these are mostly screenshots. **Trips** does show them |

- **A RAW file with a JPG or HEIC of the same photo** counts as one photo: you see the JPG. A RAW file on its own is a photo too.
- The app never changes a file. For a RAW file you see the photo that your camera put in it, or a quick conversion if that
  one is small. It can look different from your own editing.
- A very new camera may not work yet, until LibRaw, which reads the RAW files, knows it. The app then says which files it cannot read.
- The app does not look inside the libraries of Photos (Mac) and Lightroom. Export those photos to an ordinary folder first.

## Getting started

The first time you open the app, a short tutorial shows you around. You practise with drawn photos, so nothing happens to your
own. You can start it again in **Settings**, under **Tutorial**.

> [!IMPORTANT]
> PicABird moves photos to folders of its own, as described under [Your files](#your-files). Make a backup of your photos
> first, as always with programs that move files. You can turn the moving off in **Data**.

1. In **Data**, step 1, load the CSV and KML export of your sightings. All your birds are then in the app.
2. In step 2, add your photo folder and click **Scan for photos**. From then on, the app reads in new photos every time you
   open it.
3. Your online photos are downloaded in the background, one per second. The app looks for the same photo on your computer,
   marks it as a good photo and gives it the right bird. You can pause this, and it carries on the next time you open the app.
4. In **Review**, choose the bird for the photos that are left.

You can do everything by hand too: add a species, photos, sightings and notes, or move a photo to another bird.

## Using it

### Review

![The Review page: a series of photos of a black-winged kite with four suggested birds next to it, and below it a little egret](docs/review.webp)

Photos taken shortly after each other are shown as one series, with suggestions next to them. Click the bird that is right. If
the app is not sure, use **Draw a box** to draw a box around the bird: recognition then only looks there.

- **Size of the photos:** the slider at the top sets how many are in a row. They are all the same size; only the photo you draw a
  box on becomes large.
- **Approve sure suggestions** puts all series with a strong suggestion on one page. Untick what is not right.
- **Choose best photo** shows the series side by side and suggests the one where the bird itself is the sharpest.
  That says nothing about the pose of the bird.
- **Not the whole series?** Click the ticks, or start beside a photo and drag the mouse over them to switch them on or off together. Shift takes
  everything in between. Ctrl (Cmd on a Mac) with a click on the photo works too, and in the large photo the space bar.
- **Another bird** under a photo changes the bird of only that photo. The rest of the series stays. This works on every page: hold
  the mouse on a photo and press `S`, or use the button in the large photo. You see the suggestions for that photo and
  can draw a box around the bird there too. Then you carry on where you were.
- **A bird that is not in your list yet?** Type its name; the notice then has a button that adds it as a new species.
- **Possible mistakes** shows photos that already have a bird, but where recognition clearly sees another one, for example after a
  wrong click. Choose the right bird. If yours was right, click that one, and the photo does not come back there. It finds
  about three in four wrong clicks, and now and then shows a photo that was right. Recognition has not looked at every
  older photo yet; if so, the page has a button for it.
- **Undo** goes back up to a hundred choices.

### Add

Drop in a photo. The app looks for the bird itself and shows a dashed box around it; drag the box or draw your own if it is wrong.
With a box of your own, recognition only looks at that part. The whole photo is kept in the folder `birds`.

**Several photos of the same bird** give a better answer, above all if you have no sighting to go by. Drop them in together, or
use **More photos of this bird** to add them later. They decide together; untick a photo and it no longer counts.

### Species, Photos and Hearts

Click a photo to see it large, and click again for actual size. Zoom by pinching on a trackpad, and drag to move around. The
arrow keys go from photo to photo. The details (`I`) also show the camera, the lens and the settings, if they are in the file.

- **Species** can be sorted by name, last seen, most seen, most photos or family, and can show only the birds without a good
  photo, without any photo, or with a heart. The app remembers your choice.
- **Hearts** are your favourites: click the heart in the corner of a photo. You see them together in **Hearts**.
- **Good photos** come first for each bird: click the star in the large photo.
- **Main photo** is the one you see in **Species**. Open a bird, point at a good photo and click **Main photo**, or do it in the
  large photo. Until you choose one, it is your newest good photo.
- **Which part of the main photo you see** is up to you: right-click a bird in **Species** and choose **Adjust preview**. Drag
  the photo and zoom in or out. The photo itself does not change.
- **Select** lets you move several photos to another bird, compare, export or delete them at once. You can also draw a box over
  the photos with the mouse; start beside a photo, or hold Shift. Shift with a click chooses a range, and Ctrl+A (Cmd+A on a Mac)
  everything.
- **Drag a photo out of the app**, to a folder, an e-mail or a website. The original file goes along, as a copy; yours stays where it
  is. If the photo is one of those you selected, they all go along. This works on every page with photos, also in the large photo until
  you zoom in. Only the cards in **Species** stay in place, because there you choose a bird. In a browser it does not work.
- **Right-click** a photo to show the file in Finder or Explorer. This works on every page with photos, also in the large photo.
- The slider sets how many photos are in a row. Pinching on a trackpad, or Ctrl with the mouse wheel, does the same.

### Map, Locations and Overview

![The Overview page: totals and a chart of how your species list grows](docs/overview.webp)

These pages, together with **Photos** and the table in **Species**, come from the
[Observation visualiser](https://github.com/Swiepie/Observation-visualiser), with the same filters and with your own photos.
The background of the map comes from OpenStreetMap and is the only part of these pages that needs internet.
You zoom the map smoothly with the mouse wheel or by pinching on a trackpad; the + and - buttons go to the next whole level.

If your phone or camera stores the place in a photo, the map also shows photos with a bird but without a sighting. The place of a
sighting always goes first, because it is usually more exact. You can turn this off in **Settings**, under **Map**; the app then
also forgets the places it read. Reading never changes the photos.

You can also choose the place of a photo yourself: **Add location** or **Change location** in the details next to the large photo (`i`),
or **Location** for all photos you selected, in **Trips**, **Albums**, **Species**, **Photos** and **Hearts**. Click on the map, type the
name of a place where you have been before, or paste coordinates. Your choice goes before the place in the file and that of the
sighting, on the map and in the suggestions, and **Remove the location you chose** takes it back. A place you choose in a trip
goes along when you add that photo to your birds.

The place you choose is also written in the JPG and the RAW file that belongs to it, so other programs such as Apple Photos see it.
The picture and everything else in the file stay as they are: the place is added after it, and undo gives back exactly the same
file. This works for JPG and for RAW files that are built like a TIFF: ORF, ORI, NEF, NRW, CR2, ARW, DNG, PEF and RW2. Other kinds, such as CR3,
RAF and HEIC, would have to be rebuilt, so there the place is only in the app, and the app says so.

### Clean up

![The Clean up page: nearly identical photos together, with the sharpest one ticked](docs/clean-up.webp)

**Clean up** shows nearly identical photos together, or all photos of a bird on one day. Tick what you want to keep; the rest
goes to the folder `set aside`, and you can always bring it back. The sharpest is only a suggestion. Good photos and photos with
a heart are already ticked. **Compare** puts two photos side by side, and they zoom and move together.
Ticking works as in **Review**, also in **Trips**: a click on the photo itself shows it large.

**Delete** moves photos to the bin of your computer, with their RAW files, after one confirmation. The app itself never erases a photo: if a disk has
no bin, like many network drives, the file stays and the app says so. If you put a photo back from the bin, the app finds it
again with its bird. Deleted photos are not downloaded again; you can reverse that in **Data**, step 3. Nothing changes on the
sightings website itself.

### Trips

![A trip: photos straight from the camera, to keep or reject](docs/trip.webp)

Choose a folder with photos, for example straight from your camera. What you choose moves to `keep` or `reject` within that
folder, always together with the RAW file of the same name. Photos you do not choose stay where they are. Nothing is deleted or
overwritten, and everything can be undone. Want to start over? **Reset choices**, in Keep and in Reject, puts everything back.

With **One by one** you see every photo large and choose good (↑) or bad (↓); the next one follows by itself. If a photo has a
JPG and a RAW file, you see the JPG; right-click to show the RAW file in Finder or Explorer. A trip is not added to your birds by itself.

### Albums

When every photo of a trip has a choice, the app asks whether you are done. Not yet? Then you see **All photos** of the trip, and
**Finish trip** at the top is there whenever you are. Finishing turns the photos you kept into an album. No file moves: the album shows the folder `keep` of that
trip. Photos you did not choose are not in it, and **Reopen trip** takes you back to choosing.

In an album you can do the same as with your other photos: see them large with their details, give a heart, select, compare,
export and delete. **Take out of album** moves a photo to `reject`, and **Delete** moves it to the bin with its RAW file.
**With RAW** shows the photos that still have a RAW file next to them. Tick them as in **Trips**, and **Remove RAW files** moves only
their RAW files from `keep` to `reject`. With **One by one** you decide per photo: ↑ keeps the RAW file, ↓ removes it. The JPGs stay, so you can import the
folder `keep` in Apple Photos, for example, without the RAW files filling up iCloud. A photo that only exists as a RAW file stays too.
To get the space back on your own disk, delete the files in `reject` yourself.
A photo with a heart is the cover, and is also in **Hearts**. At the bottom of the page you can rename the album. Albums are not in the
download for another computer.

### Keyboard shortcuts

You can change all of these in **Settings**.

| Key | What it does |
| --- | --- |
| `1` to `4` | Choose a suggestion |
| `A` | Type another bird |
| `O` | No bird |
| `S` | Another bird for the photo under the mouse, or the large photo |
| `K` | Draw a box on the photo under the mouse, or on the first one |
| `B` | Choose the best photo of the series |
| `N` | Select all or none in the series |
| `←` `→` | Previous or next series |
| `H` | Give a heart |
| `G` | Good photo, in the large view |
| `I` | Details of the large photo |
| `F` | Large photo in full screen |
| `↑` `↓` | Good or bad, in a trip |
| `Ctrl+Z`, or `Cmd+Z` on a Mac | Undo |
| `Esc` | Back to the page you came from, like the arrow at the top; first it closes what is open |

### Settings

The app is in English or Dutch: choose the **Language** at the top of the page.

![The Species page in dark mode](docs/dark.webp)

**Light or dark** follows your computer, unless you choose one here. You also choose the style (**Standard** or **Light table**,
which has four sets of colours) and the size of the text. You can change every colour yourself, separately for light and dark, and
save a combination under a name of your own. How heavily recognition, colours, time, "seen that day", and place and season
count in the suggestions is up to you too.

New birds get an English name, or a Dutch one if most of your own list is in Dutch.

## Your files

### Where everything is

Your data is in the folder `PicABird-data` in your user folder. A new version uses the same folder.

> [!WARNING]
> The database, the backups and the file from **Download everything** contain the exact locations of your sightings, and the database also
> those in your photos. Think before you share them.

### The folders "birds", "skipped" and "set aside"

| Folder in your photo folder | What goes there | Name of the file |
| --- | --- | --- |
| `birds` | Photos with a bird | `Common Blackbird 2025-03-02.jpg`, and the next one `Common Blackbird 2025-03-02 (2).jpg` |
| `skipped` | Photos without a bird | Stays the same |
| `set aside` | What you do not keep in **Clean up** | Stays the same |

A photo keeps its own kind of file, such as `.heic`. Existing files are never overwritten.

**The RAW file goes along**, with the same new name, for every brand: a JPG or HEIC with an ORF, ARW, CR3, NEF and so on. It also
goes to the bin when you delete the photo, and comes back when you put the photo back. So do the small files in which other
programs keep your editing (XMP, AAE, DOP, PP3).

- The name alone is not enough: the app also compares when the photo was taken, and if needed the picture itself.
- When in doubt, the RAW file stays where it is, for example if two photos have that name. If you delete a photo, the app says
  which RAW file stayed.
- If you delete a photo but keep an edited version of it, the RAW file stays too.
- RAW files that stayed behind with an earlier version go along the next time you move or delete their photo.

**Back to Review** puts a photo back under its old name. In **Data** you can turn the moving off and put everything back.

### Exporting photos

**Export** copies photos to a folder you choose, with one folder per bird. Export all photos, the good ones or the hearts from
**Data**, what you filtered in **Photos**, or what you selected for a species. The files are unchanged, so a location that your
camera stored in them goes along too.

### To another computer

1. In **Data**, click **Download everything**. The zip file also has your downloaded online photos in it, and
   `photos-and-birds.csv`, a list you can open in Excel.
2. Put the zip file and your folder `birds` on a USB stick.
3. On the other computer, in **Data**, choose the zip file and click **Load**. Then add the folder and click
   **Scan for photos**. The app recognises every photo by its contents.

### Backup

Every day you use the app and something changed, it keeps a copy of your birds, hearts, notes, albums and settings in the folder
`backup` of `PicABird-data`. **Your photos themselves are not in it.** The last backup of seven days and of twelve months stays.

In **Data**, under **Backup**, you make one yourself or restore one. Choices from the backup win, and what you added since stays.
The app first makes a backup of how it is now. Then it reads in your photos, so the files go to the right folder again.

The backups are on the same disk as your data. If you also want to be safe when that disk breaks, copy the folder `backup` to
another disk now and then. On another computer you load such a file like the one from **Download everything**.

### Coming from Vogelfotos

PicABird is the new version of Vogelfotos. It starts in English; choose Dutch in **Settings**. It uses the same data, so
your photos, choices, colours and folders are kept. Folders that already exist keep their Dutch names, such as
`Vogelfotos-gegevens` and `vogels`.

## How a suggestion is made

1. **Recognition**: the model [Birder](https://huggingface.co/birder-project/rope_vit_reg4_b14_capi-intermediate-eu-common)
   looks at the photo. It knows 700 bird species of Europe and its surroundings. This happens on your own computer, without
   internet. A second model, [RF-DETR](https://github.com/roboflow/rf-detr), first finds where the bird is, so recognition also
   looks closely at a small bird. You do not see that; if it goes wrong, draw a box yourself.
2. **Colour and time**: how well the photo fits your sightings and photos of that day. Colour counts for 60% and time for 40%.
   Up to an hour's difference with your sighting matters little.
3. **Place and season**: the [BirdNET Geomodel](https://github.com/birdnet-team/geomodel) knows how often people see each species
   at a place in a week of the year. A bird that is seldom there goes down in the list, but it never disappears. It is never one of
   the sure suggestions either, unless you entered it that day. The place comes from the photo, else from your sightings within three days, else from
   where you usually are. This too happens on your own computer, so nobody hears where you were.

So when the model is in doubt, a bird you saw that day goes first. These are the usual proportions; you can change them in
**Settings**. If the model sees a species that is not in your database yet, you can add it right away. It does not know hybrids
or birds from outside Europe; you choose those yourself.

On 704 recent photos of 89 common species from Belgium and the Netherlands, the right bird came first in 93% of cases and was
among the first three in 98%, when the model only had to choose from those 89. Among all 700 species it came first in 87%, and
in 85% without finding the bird first. With place and season that was 94% instead of 88%, on 652 photos added later. On 292
photos of 170 rarer species it stayed at 83%. Measure it yourself with `python -m tools.measure`.

When you open a photo of a bird, the app puts the photos of that same bird next to it that come closest: mostly by how the bird
itself looks to the model, and for a small part by colour and time. On 800 photos of males and females of 16 species, the
closest photo showed the same sex in 82% of cases. With only the colours of the whole photo that was 53%, no better than chance.
Photos that already had their bird before recognition looked at them are looked at when the app opens, at most two minutes each time.

## Credits and licences

The bird photos in the pictures of this README are © Siebe Haché, all rights reserved. Please do not use them without permission.

PicABird is built on the work of others. With thanks to:

- **[Birder](https://gitlab.com/birder/birder)** by Ofer Hasson, for bird recognition. The app uses the model
  [rope_vit_reg4_b14_capi-intermediate-eu-common](https://huggingface.co/birder-project/rope_vit_reg4_b14_capi-intermediate-eu-common),
  under the [Apache 2.0 licence](https://www.apache.org/licenses/LICENSE-2.0). Changed for this app: converted to
  ONNX and reduced to 8 bits.
- **[RF-DETR](https://github.com/roboflow/rf-detr)** by Roboflow, for finding the bird in a photo. The app uses the 8-bit version of
  [rfdetr_nano-ONNX](https://huggingface.co/onnx-community/rfdetr_nano-ONNX), under the
  [Apache 2.0 licence](https://www.apache.org/licenses/LICENSE-2.0).
- **[BirdNET Geomodel](https://github.com/birdnet-team/geomodel)** by the BirdNET team, for which birds you can expect at a place and
  time of year. The model is under the [Apache 2.0 licence](https://www.apache.org/licenses/LICENSE-2.0).
- **[BirdNET-Analyzer](https://github.com/birdnet-team/BirdNET-Analyzer)** by the BirdNET team, for the Dutch bird names, from the labels of version 2.4. Changed: only the
  translated names, with about sixty added. The code of BirdNET-Analyzer is under MIT, the models under
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). For `picabird/dutch.json` we follow the latter:
  no commercial use, credit the source and share under the same licence.
- **[OpenStreetMap](https://www.openstreetmap.org/copyright)** and its contributors, for the background of the map. The map data is
  under the [Open Database License](https://opendatacommons.org/licenses/odbl/).
- **[IBM Plex Sans](https://github.com/IBM/plex)**, the font of the Light table style, under the
  [SIL Open Font License 1.1](picabird/static/plex/LICENSE).
- **[Leaflet](https://leafletjs.com)** (BSD 2-Clause) and
  **[Leaflet.markercluster](https://github.com/Leaflet/Leaflet.markercluster)** (MIT), for the map.
- **[waarnemingen.be](https://waarnemingen.be)**, **[waarneming.nl](https://waarneming.nl)** and **[Observation.org](https://observation.org)** by Observation International
  and local partners, for your own sightings and photos. This app is not theirs.
- **[LibRaw](https://www.libraw.org)** by LibRaw LLC, for RAW files, under the
  [LGPL 2.1](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html), through **[rawpy](https://github.com/letmaik/rawpy)** by
  Maik Riechert (MIT).
- **[libheif](https://github.com/strukturag/libheif)** and **[libde265](https://github.com/strukturag/libde265)** by struktur AG,
  for HEIC photos, under the [LGPL 3](https://www.gnu.org/licenses/lgpl-3.0.html), through
  **[pi-heif](https://github.com/bigcat88/pillow_heif)** by the Pillow-Heif contributors (BSD 3-Clause).
- The Python packages in `requirements.txt`, `requirements-formats.txt` and `requirements-recognition.txt`.

All licence texts are in [picabird/licences](picabird/licences), and in the app in **Settings**, under **Version**. The texts of
the Python packages are added when building, with `python -m tools.licenses`.

## For developers

```
run.py             starts the app
picabird/
  app.py           puts the app together
  desktop.py       the window
  dragout.py       dragging photos out of the window
  opening.py       the opening screen, while the rest loads (screen/)
  bird.py          the bird on Windows, before there is a window
  ahead.py         reads the large files of the window on Windows in time
  icon/            the icon for the Dock and taskbar
  pages/           the pages: species, review, add, photo, clean up, trips, location, data, website, settings, tutorial
  web.py           helpers for the pages
  single.py        one app at a time
  jobs.py          tasks in the background
  db.py            database and settings
  legacy.py        names from when the app was called Vogelfotos
  exports.py       reading CSV and KML
  export_photos.py copying photos to a folder
  scan.py          reading in photo folders
  formats.py       the kinds of photo files, and reading them
  exif.py          what the camera wrote in a photo file
  camera.py        the camera, lens and settings of a photo
  images.py        small image and colours of a photo
  looks.py         styles, your own colours and text size
  weights.py       what weighs heavily in a suggestion
  history.py       undo
  keys.py          the keys
  names.py         Dutch names (dutch.json)
  language.py      the language of the app (nl.json has the Dutch texts)
  match.py         linking photos to birds
  recognise.py     recognising birds with the model
  mistakes.py      photos where recognition sees another bird than you chose
  spot.py          finding where the bird is in a photo
  expected.py      which birds you can expect at a place and time of year
  online.py        downloading online photos
  organise.py      moving to "birds"
  places.py        the place of a photo, from the file or chosen by you
  place_files.py   putting that place in the photo and its RAW file
  geotag.py        writing a place in one file, and taking it out again
  similar.py       photos that look alike
  trash.py         to the bin
  trips.py         sorting a trip
  update.py        getting and installing a new version
  licences/        licences of what we use
  transfer.py      downloading and loading everything
  backup.py        a backup every day
  templates/  static/
frontend/          map, filters, tables and chart in TypeScript; the output is in static/gen
tools/             fetching, converting and measuring the models
tests/             with made-up data
docs/              the pictures in this README
```

Run the tests, which use made-up data:

```
python -m pip install -r requirements.txt -r requirements-formats.txt -r requirements-recognition.txt pytest
python -m tools.get_model
python -m pytest
```

`python -m tools.get_model` fetches the models once; `start.bat` and `start.command` do this by themselves.

A new text in the app goes through `tr("…")`, or `trn` for singular and plural, with its Dutch translation in
`picabird/nl.json`. A test says so if one is missing.

What is new in a version is in `picabird/news.json`, in English and Dutch. The first block has no number,
because GitHub only gives it one when building. For a new version, give that block its number and day, and put a new block above it. The
app shows them in **Settings**, under **Version**, and the first block becomes the text of the release.

Changed something in `frontend/`? Then run `npm ci` and `npm run build` there, and commit the output too.

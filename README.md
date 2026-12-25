# PickABird

Your own database of every bird you have seen, with your own photos. An ordinary app for Windows and Mac that
only works on your own computer.

## Getting started

- **Windows**: unpack `PickABird-Windows.zip` and double-click `PickABird.exe`. If Windows warns you,
  choose **More info** and **Run anyway**.
- **Mac** (Apple silicon, macOS 14 or newer): unpack `PickABird-Mac.zip` and double-click `PickABird`. If macOS blocks the
  app, go to **System Settings → Privacy & Security** and choose **Open Anyway**.

You get the warning because the app has no paid signature. The zips are under
[Releases](https://github.com/Swiepie/PickABird/releases/latest).

You can also run it without those zips, with Python 3.11 or newer: `start.bat` on Windows, `bash start.command` on a Mac.
With a very new Python version, bird recognition may not work yet; the rest of the app does.

## Updating

In **Settings**, under **Version**, click **Check for updates** and then **Update now**. The app downloads the new version,
closes, puts it in the same place and opens again. Your data and photos stay. If it fails, you get the previous version back.

## Using it

1. **Data**, step 1: load your CSV and KML from waarnemingen.be, waarneming.nl or observation.org. All your birds are then in the app.
2. Step 2: add your photo folder and click **Read in photos**. After that the app reads in new photos by itself, every time you open it.
3. All your online photos are downloaded by themselves, one per second in the background. The app looks for the same JPG
   on your computer. That one becomes a good photo and gets the right bird at once. You can pause this, and
   after closing the app it carries on the next time.
4. **Review**: the other photos, per series, with suggestions. Click the bird that is right. If the app is not sure, draw
   a box around the bird with **Draw a box**: recognition then only looks there.
5. **Add**: drop in a photo and draw a box around the bird. Recognition only looks at that part;
   the whole photo is kept in the folder `birds`. Drop in several photos of the same bird together and they are
   judged together too.

Reviewing faster:

- **Keys**: `1` to `4` choose a suggestion, `O` means no bird, `A` another bird, `K` a box, `B` the best photo,
  and the arrow keys take you to the next or previous series. You can choose other keys in **Settings**.
- **Not all photos of a series**: click the tick, or drag the mouse over photos to switch them on or off together. `N` or the button
  chooses all or none, Shift takes everything in between, and Ctrl (Cmd on a Mac) with a click on the photo works too. In the large photo it is
  the space bar.
- **Undo**: Ctrl+Z (Cmd+Z on a Mac) or the button after every choice, up to a hundred choices back.
- **Approve sure ones together**: all series with a strong suggestion on one page. Untick what is not right.
- **Choose best photo**: the series side by side, with the sharpest as suggestion. That says nothing about the pose of the bird.
- **Hearts**: click the heart in the corner of a photo, or press `H`. You see them together in **Hearts**.
- **Good photo**: click the star in the large photo, or press `G`.
- **Select**: move several photos to another bird, compare, export or delete them at once. Or draw a box over the photos with the
  mouse. Shift chooses a range, Ctrl+A (Cmd+A) everything.

**Map**, **Locations**, **Photos**, **Overview** and the table in **Species** are the pages of the
[Observation visualiser](https://github.com/Swiepie/Observation-visualiser), with the same filters and with your own
photos. Only the map itself (the background from OpenStreetMap) needs internet.

In **Species** and **Photos** the slider sets how many are in a row. You can also pinch on a trackpad,
or use Ctrl and the mouse wheel.

Click a photo to see it large, and again for actual size. On a trackpad you zoom by pinching. When zoomed in you move in every direction, also by dragging. The arrow keys go from photo to photo, and Enter opens them.
In the large photo, `I` shows the details on the right, and `F` puts only the photo in full screen. Everything can be done by hand too: adding a species,
photos, sightings and notes, or moving a photo to another bird.

In **Settings** you choose the style: Standard or Light table. Light table has four sets of colours. With every style and
set you can change all colours yourself, separately for light and dark, and go back to the original. Save a combination you
like under a name of your own; it also comes along to another computer. You also choose
the size of the text there, and how heavily recognition, colours, time and "seen that day" count in the suggestions.

New birds get an English name, or a Dutch one if most of your own list is in Dutch.

## Clean up

**Clean up** shows nearly identical photos together, or all photos of a bird on one day. You click what you keep; the
rest goes to the folder `set aside`, and you can always bring them back from there. The sharpest is only a suggestion, and photos
with a heart and good photos are already ticked. **Compare** puts two photos side by side: they zoom and move together.

**Delete** moves photos to the bin of your computer, after one confirmation. The app itself never erases a photo:
if a disk cannot use a bin, like many network drives, the file stays and the app says so.
If you put a photo back from the bin, the app finds it again when reading in, with its bird. Deleted photos are
not downloaded again either; you can reverse that in **Data**, step 3. Nothing changes on the sightings website itself.

## Sorting a trip

In **Trips** you choose a folder with photos, for example straight from your camera. What you choose moves within that folder to
`keep` or `reject`, always together with the ORF file of the same name. Without a choice a photo stays where it is. You only
see the JPGs; right-click to show the ORF file in Finder or Explorer. Nothing is deleted or overwritten,
and everything can be undone. With **One by one** you see every photo large and choose good (↑) or bad (↓); the next one
follows by itself. A trip is not added to your birds by itself.

## The folders "birds", "skipped" and "set aside"

A photo with a bird moves to the folder `birds` in your photo folder and is then called, for example,
`Common Blackbird 2025-03-02.jpg`, and the next one `Common Blackbird 2025-03-02 (2).jpg`. This only applies to JPGs: a RAW file
with the same name stays where it is. Existing files are never overwritten. A skipped photo moves to the folder `skipped` and keeps its name, and what you do not keep in Clean up goes to `set aside`. **Back to Review** puts a
photo back under its old name, and in **Data** you can turn this off and put everything back.
Make a backup of your photos first, as always with programs that move files.

## Exporting photos

**Export** copies photos to a folder you choose, with one folder per bird: all, the good ones or the hearts in
**Data**, what you filtered in **Photos**, or what you selected for a species. The files are unchanged, so
a location that your camera stored in them goes along too.

## To another computer

Put on a USB stick: the file from **Download everything** (which includes your downloaded online photos) and your folder `birds`. On the other computer you choose
the zip file under **Load**, add the folder and click **Read in photos**. The app recognises every
photo by its contents. The zip also contains `photos-and-birds.csv`, a list you can open in Excel.

## Coming from Vogelfotos

PickABird is the new, English version of Vogelfotos. It uses the same data, so your photos, choices, colours and folders are kept.
Folders that already exist keep their Dutch names.

## How a suggestion is made

1. **Recognition**: the model [Birder](https://huggingface.co/birder-project/rope_vit_reg4_b14_capi-intermediate-eu-common)
   looks at the photo and knows 700 bird species of Europe and its surroundings. This happens on your own computer, without internet.
2. **Colour and time**: how well the photo fits your sightings and photos of that day. Colour counts for 60%, time for
   40%, and up to an hour's difference with your sighting matters little.

Those are the usual proportions; you can change them in **Settings**. So a bird you saw that day gets priority when the model is in doubt. If the model sees a species that is not in your
database yet, you can add it right away. The model does not know hybrids.

The model does not know birds from outside Europe; you choose those yourself. On 356 recent
photos of 89 common species from Belgium and the Netherlands, the right bird came first in 93% of cases and was among
the first three in 98%, when the model only had to choose from those 89. Measure it yourself with `python -m tools.measure`.

## With thanks to

- **[Birder](https://gitlab.com/birder/birder)** by Ofer Hasson, for bird recognition. The app uses the model
  [rope_vit_reg4_b14_capi-intermediate-eu-common](https://huggingface.co/birder-project/rope_vit_reg4_b14_capi-intermediate-eu-common),
  under the [Apache 2.0 licence](https://www.apache.org/licenses/LICENSE-2.0). Changed for this app: converted to
  ONNX and reduced to 8 bits.
- **[BirdNET-Analyzer](https://github.com/birdnet-team/BirdNET-Analyzer)** by the BirdNET team, for the Dutch bird names, from the labels of version 2.4. Changed: only the
  translated names, with about sixty added. The code of BirdNET-Analyzer is under MIT, the models under
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). For `pickabird/dutch.json` we follow the latter:
  no commercial use, credit the source and share under the same licence.
- **[OpenStreetMap](https://www.openstreetmap.org/copyright)**, for the background of the map.
- **[IBM Plex Sans](https://github.com/IBM/plex)**, the font of the Light table style, under the
  [SIL Open Font License 1.1](pickabird/static/plex/LICENSE).
- **[Leaflet](https://leafletjs.com)** (BSD 2-Clause) and
  **[Leaflet.markercluster](https://github.com/Leaflet/Leaflet.markercluster)** (MIT), for the map.
- **[waarnemingen.be](https://waarnemingen.be)** and **[Observation.org](https://observation.org)** by Observation International
  and local partners, for your own sightings and photos. This app is not theirs.
- The Python packages in `requirements.txt` and `requirements-recognition.txt`.

All licence texts are in [pickabird/licences](pickabird/licences), and in the app in **Settings**, under **Version**. The texts of
the Python packages are added when building, with `python -m tools.licenses`.

## Where is everything?

In the folder `PickABird-data` in your user folder, or in `Vogelfotos-gegevens` if you already had that. A new version uses the same folder.
The database and the download contain exact locations: do not just share them.

## Structure

```
run.py             starts the app
pickabird/
  app.py           puts the app together
  desktop.py       the window
  icon/            the icon for the Dock and taskbar
  pages/           the pages: species, review, add, photo, clean up, trips, data, website, settings
  web.py           helpers for the pages
  single.py        one app at a time
  jobs.py          tasks in the background
  db.py            database and settings
  legacy.py        names from when the app was called Vogelfotos
  exports.py       reading CSV and KML
  export_photos.py copying photos to a folder
  scan.py          reading in photo folders
  images.py        date, small image and colours of a photo
  looks.py         styles, your own colours and text size
  weights.py       what weighs heavily in a suggestion
  history.py       undo
  keys.py          the keys
  names.py         Dutch names (dutch.json)
  match.py         linking photos to birds
  recognise.py     recognising birds with the model
  online.py        downloading online photos
  organise.py      moving to "birds"
  similar.py       photos that look alike
  trash.py         to the bin
  trips.py         sorting a trip
  update.py        getting and installing a new version
  licences/        licences of what we use
  transfer.py      downloading and loading everything
  templates/  static/
frontend/          map, filters, tables and chart in TypeScript; the output is in static/gen
tools/             fetching, converting and measuring the model
tests/             with made-up data
```

Testing: `python -m pip install -r requirements-recognition.txt pytest` and `python -m pytest`.
Changed something in `frontend/`? Then run `npm ci` and `npm run build` there, and commit the output too.
Fetching the model: `python -m tools.get_model` (happens by itself with `start.bat` and `start.command`).

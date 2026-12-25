import { setupBackLink } from "../components/back";
import { element, formatDate, formatNumber, h, locationLink, speciesLink } from "../components/dom";
import { readFilters, writeFilters } from "../components/filters";
import { showGallery } from "../components/gallery";
import { startPage } from "../components/page";
import { setupPhotoOrder } from "../components/photo-order";
import { tr, trn } from "../language";
import type { Dataset, Sighting } from "../models/types";
import { allPhotos } from "../stats/photos";

const GOOD_KEY = "only-good-photos";
const onlyGood = element<HTMLInputElement>("only-good");
onlyGood.checked = localStorage.getItem(GOOD_KEY) === "yes";

const HEARTS_KEY = "only-hearts";
const onlyHearts = element<HTMLInputElement>("only-hearts");
onlyHearts.checked = localStorage.getItem(HEARTS_KEY) === "yes";

let redraw = () => {};
const oldestFirst = setupPhotoOrder(() => redraw());

onlyGood.addEventListener("change", () => {
    localStorage.setItem(GOOD_KEY, onlyGood.checked ? "yes" : "no");
    redraw();
});

onlyHearts.addEventListener("change", () => {
    localStorage.setItem(HEARTS_KEY, onlyHearts.checked ? "yes" : "no");
    redraw();
});

const render = (dataset: Dataset, selection: Sighting[]): void => {
    redraw = () => render(dataset, selection);
    const photos = allPhotos(dataset, selection, oldestFirst()).filter(
        ({ photo }) => (photo.good || !onlyGood.checked) && (photo.heart || !onlyHearts.checked),
    );
    element<HTMLInputElement>("export-keys").value = photos.map(({ photo }) => photo.key).join(",");
    element<HTMLButtonElement>("export-photos").disabled = photos.length === 0;
    element("photo-count").textContent = 
        trn(photos.length, "{count} photo", "{count} photos", { count: formatNumber(photos.length) });
    element("no-photos").hidden = dataset.photos.length > 0;
    showGallery(
        photos.map(({ photo, date, species, area }) => {
            const day = date ? formatDate(date) : tr("no date");
            return {
                photo,
                caption: [species.name, day, area].filter(Boolean).join(" · "),
                below: [
                    speciesLink(species.key, species.name),
                    ` · ${day}`,
                    h("div", { class: "muted" }, area ? locationLink({ g: area }, area) : tr("No location")),
                ],
            };
        }),
    );
};

// If you came from a location page (?g= or ?l=), you can go back there.
const params = new URLSearchParams(location.search);
if (params.has("g") || params.has("l")) {
    const back = element<HTMLAnchorElement>("back");
    const base = document.body.dataset.locationUrl ?? "/location/";
    back.href = `${base}?${params}`;
    back.hidden = false;
    // The place filled in by the button does not stick on the other pages.
    back.addEventListener("click", () => writeFilters({ ...readFilters(), area: "", location: "" }));
    setupBackLink();
}

startPage({ render });

import { setupBackLink } from "../components/back";
import { bars } from "../components/bars";
import { element, formatDate, formatMonth, formatNumber, h, locationLink, sightings, speciesLink, statTiles } from "../components/dom";
import { readFilters, writeFilters } from "../components/filters";
import { startPage } from "../components/page";
import { heartButton, thumbnail } from "../components/photo";
import { speciesColumns } from "../components/species-table";
import { renderTable, type SortState } from "../components/table";
import { tr } from "../language";
import { compareAreas } from "../stats/locations";
import { overview } from "../stats/overview";
import { allPhotos, pickPhotos } from "../stats/photos";
import { speciesList } from "../stats/speciesList";

// ?g= is a whole area, ?l= one sub-area.
const params = new URLSearchParams(window.location.search);
const area = params.get("g") ?? "";
const location = area ? "" : (params.get("l") ?? "");
const sort: SortState = { column: 1, ascending: false };

element("show-on-map").addEventListener("click", () => writeFilters({ ...readFilters(), area, location }));

setupBackLink();

// The Photos tab opens with this place filled in; the address remembers where you came from.
const allPhotosLink = element<HTMLAnchorElement>("all-photos");
allPhotosLink.href += `?${new URLSearchParams(area ? { g: area } : { l: location })}`;
allPhotosLink.addEventListener("click", () => writeFilters({ ...readFilters(), area, location }));

startPage({
    // This page is already about one place.
    hiddenFilters: ["location"],
    render: (dataset, selection) => {
        const places = dataset.locations.filter((item) => (area ? item.area === area : item.id === location));
        element("place").hidden = places.length === 0;
        element("unknown").hidden = places.length > 0;
        element("show-on-map").hidden = places.length === 0;
        if (places.length === 0) return;

        const name = area || location;
        document.title = `${name} · PicABird`;
        element("place-name").textContent = name;

        const ids = new Set(places.map((item) => item.id));
        const here = selection.filter((sighting) => ids.has(sighting.locationId));
        element("place-details").hidden = here.length === 0;
        element("not-seen").hidden = here.length > 0;
        element("parent").replaceChildren(
            ...(location && places[0].subarea
                ? [`${tr("Sub-area of")} `, locationLink({ g: places[0].area }, places[0].area)]
                : []),
        );
        if (here.length === 0) return;

        const [found] = compareAreas(dataset, here);
        statTiles(element("place-stats"), [
            [tr("Visits"), found.visits],
            [tr("Species"), found.species],
            [tr("New species"), found.newSpecies],
            [tr("Sightings"), found.sightings],
        ]);

        const parts = area ? found.subareas : [];
        element("parts-section").hidden = parts.length === 0;
        element("parts").replaceChildren(
            ...[...parts]
                .sort((a, b) => b.sightings - a.sightings)
                .map((part) =>
                    h(
                        "li",
                        {},
                        locationLink({ l: part.locationId ?? "" }, part.name),
                        ` · ${sightings(part.sightings)}`,
                    ),
                ),
        );

        const picked = pickPhotos(dataset, here);
        const pictures = picked.map(({ photo, date, species }) => ({ photo, caption: `${species.name} · ${formatDate(date)}` }));
        element("photos-section").hidden = picked.length === 0;
        const total = allPhotos(dataset, here).length;
        allPhotosLink.textContent = total === 1 ? tr("View in Photos") : tr("View all {count} photos", { count: formatNumber(total) });
        element("photos").replaceChildren(
            ...picked.map(({ date, species }, i) =>
                h(
                    "li",
                    {},
                    thumbnail(pictures, i),
                    heartButton(pictures[i].photo),
                    h("div", {}, speciesLink(species.key, species.name), ` · ${formatDate(date)}`),
                ),
            ),
        );

        renderTable(element("species-table"), { columns: speciesColumns, rows: speciesList(dataset, here), sort });
        bars(
            element("per-month"),
            overview(dataset, here).perMonth.map((row) => ({ label: formatMonth(row.month), value: row.sightings })),
        );
    },
});

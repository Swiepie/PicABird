/** What you see when you click a sighting on the map. */
import { tr } from "../language";
import type { Dataset, Sighting } from "../models/types";
import { chronological, indexSpecies } from "../stats/species";
import { formatDate, h, locationLink, speciesLink } from "./dom";
import { thumbnail } from "./photo";

/** Returns a function that builds the contents of a popup, only when you click. */
export function popupBuilder(dataset: Dataset): (sightings: Sighting[]) => HTMLElement {
    const species = indexSpecies(dataset);

    return (sightings) =>
        h(
            "div",
            { class: "popup" },
            // Several sightings can be at the same point: newest first.
            ...[...sightings].sort((a, b) => chronological(b, a)).map((sighting) => {
                const group = species.of(sighting);
                const date = (sighting.date ? formatDate(sighting.date) : tr("no date")) + (sighting.time ? `, ${sighting.time}` : "");
                const photos = dataset.photos
                    .filter((photo) => photo.sightingId === sighting.id)
                    .map((photo) => ({ photo, caption: `${group.name} · ${date}` }));
                return h(
                    "article",
                    {},
                    h("strong", {}, speciesLink(group.key, group.name)),
                    h("div", {}, date + (sighting.count > 1 ? ` · ${tr("{count} individuals", { count: sighting.count })}` : "")),
                    // A place you chose yourself says nothing about the location of the sighting.
                    ...(sighting.chosenPlace === undefined && sighting.locationId ? [h("div", {}, locationLink({ l: sighting.locationId }, sighting.locationId))] : []),
                    ...(sighting.chosenPlace ? [h("div", {}, sighting.chosenPlace)] : []),
                    ...(sighting.fromPhoto && sighting.chosenPlace === undefined ? [h("div", { class: "muted" }, tr("Place from the photo"))] : []),
                    // At most three in the little window; the large view browses through all of them.
                    ...photos.slice(0, 3).map((_, i) => thumbnail(photos, i)),
                );
            }),
        );
}

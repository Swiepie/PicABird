/** What every page with data does: load, filter and draw. */
import { tr } from "../language";
import type { Dataset, Sighting } from "../models/types";
import { applyFilters } from "../stats/filter";
import { element, formatNumber, sightings } from "./dom";
import { type HiddenFilter, setupFilters } from "./filters";
import { followChanges } from "./photo";

export interface PageOptions {
    /** Called again on every filter change. */
    render: (dataset: Dataset, selection: Sighting[]) => void;
    hiddenFilters?: HiddenFilter[];
}

async function loadDataset(): Promise<Dataset> {
    const inside = document.getElementById("data");
    if (inside) {
        inside.remove();
        return JSON.parse(inside.textContent ?? "");
    }
    const response = await fetch(element("content").dataset.url ?? "");
    if (!response.ok) throw new Error(`Answer ${response.status}`);
    return response.json();
}

export async function startPage({ render, hiddenFilters = [] }: PageOptions): Promise<void> {
    const content = element("content");
    try {
        const dataset = await loadDataset();
        content.classList.remove("loading");
        content.removeAttribute("aria-busy");
        content.querySelector(".skeleton")?.remove();
        if (dataset.sightings.length === 0) {
            content.hidden = true;
            element("empty").hidden = false;
            element("page-heading").hidden = true;
            return;
        }
        followChanges(dataset.photos);
        // Make it visible first: the map needs its real size.
        content.hidden = false;
        // A photo without a sighting does not count as one.
        const real = (list: Sighting[]) => list.filter((sighting) => sighting.locationId).length;
        const total = real(dataset.sightings);
        const update = (selection: Sighting[]) => {
            element("result-count").textContent =
                tr("{count} of {sightings}", { count: formatNumber(real(selection)), sightings: sightings(total) });
            render(dataset, selection);
        };
        const filters = setupFilters(dataset, (next) => update(applyFilters(dataset, next)), hiddenFilters);
        update(applyFilters(dataset, filters));
    } catch (error) {
        console.error(error);
        content.hidden = content.hidden || content.classList.contains("loading");
        const message = element("load-error");
        message.textContent = tr("Your data could not be shown. Restart the app.");
        message.hidden = false;
    }
}

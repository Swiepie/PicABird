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
    const response = await fetch(element("content").dataset.url ?? "");
    if (!response.ok) throw new Error(`Answer ${response.status}`);
    return response.json();
}

export async function startPage({ render, hiddenFilters = [] }: PageOptions): Promise<void> {
    try {
        const dataset = await loadDataset();
        if (dataset.sightings.length === 0) {
            element("empty").hidden = false;
            element("page-heading").hidden = true;
            return;
        }
        followChanges(dataset.photos);
        // Make it visible first: the map needs its real size.
        element("content").hidden = false;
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
        const message = element("load-error");
        message.textContent = tr("Your data could not be shown. Restart the app.");
        message.hidden = false;
    }
}

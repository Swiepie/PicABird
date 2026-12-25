/** Figures per species: for the species table. */
import type { Dataset, Sighting } from "../models/types";
import { indexSpecies, type SpeciesGroup } from "./species";

export interface SpeciesRow extends SpeciesGroup {
    sightings: number;
    first: string;
    last: string;
}

export function speciesList(dataset: Dataset, selection: Sighting[]): SpeciesRow[] {
    const species = indexSpecies(dataset);
    const rows = new Map<string, SpeciesRow>();
    for (const sighting of selection) {
        const group = species.of(sighting);
        const row = rows.get(group.key);
        if (!row) {
            rows.set(group.key, { ...group, sightings: 1, first: sighting.date, last: sighting.date });
            continue;
        }
        row.sightings++;
        if (sighting.date < row.first) row.first = sighting.date;
        if (sighting.date > row.last) row.last = sighting.date;
    }
    return [...rows.values()].sort((a, b) => b.sightings - a.sightings || a.name.localeCompare(b.name, "en"));
}

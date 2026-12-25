/** Comparison between areas and their sub-areas. */
import { tr } from "../language";
import type { Dataset, Location, Sighting } from "../models/types";
import { chronological, countSpecies, indexSpecies } from "./species";

export interface PlaceStats {
    name: string;
    /** Only for a sub-area: the full location name. */
    locationId?: string;
    /** Days with at least one bird sighting. */
    visits: number;
    species: number;
    /** Species you saw here for the very first time, within your whole export. */
    newSpecies: number;
    sightings: number;
}

export interface AreaStats extends PlaceStats {
    subareas: PlaceStats[];
}

export function compareAreas(dataset: Dataset, selection: Sighting[]): AreaStats[] {
    const species = indexSpecies(dataset);
    const locations = new Map<string, Location>(dataset.locations.map((location) => [location.id, location]));

    // "New" is determined over all sightings, not only the filtered ones.
    const firstIds = new Set<number>();
    const seen = new Set<string>();
    for (const sighting of [...dataset.sightings].sort(chronological)) {
        const group = species.of(sighting);
        if (group.hybrid || seen.has(group.key)) continue;
        seen.add(group.key);
        firstIds.add(sighting.id);
    }

    const stats = (name: string, rows: Sighting[]): PlaceStats => ({
        name,
        visits: new Set(rows.map((sighting) => sighting.date)).size,
        species: countSpecies(rows, species),
        newSpecies: rows.filter((sighting) => firstIds.has(sighting.id)).length,
        sightings: rows.length,
    });

    const areas = new Map<string, Map<string, Sighting[]>>();
    for (const sighting of selection) {
        const location = locations.get(sighting.locationId);
        const area = location?.area ?? sighting.locationId;
        const subarea = location?.subarea ?? "";
        const parts = areas.get(area) ?? new Map<string, Sighting[]>();
        areas.set(area, parts);
        const rows = parts.get(subarea) ?? [];
        parts.set(subarea, rows);
        rows.push(sighting);
    }

    return [...areas].map(([area, parts]) => ({
        ...stats(area, [...parts.values()].flat()),
        // Only expandable if there really is a sub-area.
        subareas:
            parts.size === 1 && parts.has("")
                ? []
                : [...parts].map(([part, rows]) => ({
                      ...stats(part || tr("(no sub-area)"), rows),
                      locationId: rows[0].locationId,
                  })),
    }));
}

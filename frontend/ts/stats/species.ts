/** What counts as a species, and what it is called. */
import type { Dataset, Sighting } from "../models/types";

export interface SpeciesGroup {
    /** The scientific name. */
    key: string;
    name: string;
    family: string;
    hybrid: boolean;
}

export interface SpeciesIndex {
    groups: Map<string, SpeciesGroup>;
        of(sighting: Sighting): SpeciesGroup;
}

export function indexSpecies(dataset: Dataset): SpeciesIndex {
    // Subspecies were already added to their species when loading.
    const groups = new Map(
        dataset.species.map(({ id, name, family, hybrid }) => [id, { key: id, name, family, hybrid }]),
    );
    return {
        groups,
        of: (sighting) => {
            const group = groups.get(sighting.speciesId);
            if (!group) throw new Error(`Unknown species: ${sighting.speciesId}`);
            return group;
        },
    };
}

/** Oldest first. Without a time, a sighting counts as the last one of that day. */
export function chronological(a: Sighting, b: Sighting): number {
    return a.date.localeCompare(b.date) || (a.time || "99:99").localeCompare(b.time || "99:99") || a.id - b.id;
}

/** Number of different species in a list of sightings, without hybrids. */
export function countSpecies(sightings: Sighting[], index: SpeciesIndex): number {
    const keys = new Set<string>();
    for (const sighting of sightings) {
        const group = index.of(sighting);
        if (!group.hybrid) keys.add(group.key);
    }
    return keys.size;
}

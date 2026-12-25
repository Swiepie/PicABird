/** Totals, top species, growth of the species list and sightings per month and weekday. */
import type { Dataset, Location, Sighting } from "../models/types";
import { chronological, countSpecies, indexSpecies, type SpeciesIndex } from "./species";
import { speciesList, type SpeciesRow } from "./speciesList";

export interface Overview {
    sightings: number;
    species: number;
    areas: number;
    days: number;
    topSpecies: SpeciesRow[];
    /** Every month between the first and the last, including empty ones. */
    perMonth: { month: string; sightings: number }[];
    /** Monday to Sunday. */
    perWeekday: number[];
    /** The same months as perMonth. */
    growth: GrowthMonth[];
}

export interface GrowthMonth {
    month: string;
    /** Species you saw for the first time this month, in the order of that first time. */
    added: { key: string; name: string }[];
    /** Number of species up to and including this month. */
    total: number;
}

/**
 * How the species list grows over the given months. Counts within the selection:
 * with a filter, "new" is the first time within that filter. Hybrids do not count.
 */
function growth(selection: Sighting[], index: SpeciesIndex, months: string[]): GrowthMonth[] {
    const seen = new Set<string>();
    const perMonth = new Map<string, GrowthMonth["added"]>();
    for (const sighting of [...selection].sort(chronological)) {
        const group = index.of(sighting);
        if (group.hybrid || seen.has(group.key)) continue;
        seen.add(group.key);
        const month = sighting.date.slice(0, 7);
        const added = perMonth.get(month) ?? [];
        added.push({ key: group.key, name: group.name });
        perMonth.set(month, added);
    }
    let total = 0;
    return months.map((month) => {
        const added = perMonth.get(month) ?? [];
        total += added.length;
        return { month, added, total };
    });
}

export function overview(dataset: Dataset, selection: Sighting[], top = 10): Overview {
    const areas = new Map<string, Location>(dataset.locations.map((location) => [location.id, location]));
    const counts = new Map<string, number>();
    for (const sighting of selection) {
        const month = sighting.date.slice(0, 7);
        counts.set(month, (counts.get(month) ?? 0) + 1);
    }

    const perMonth: Overview["perMonth"] = [];
    const months = [...counts.keys()].sort();
    if (months.length > 0) {
        let [year, number] = months[0].split("-").map(Number);
        for (;;) {
            const month = `${year}-${String(number).padStart(2, "0")}`;
            perMonth.push({ month, sightings: counts.get(month) ?? 0 });
            if (month >= months[months.length - 1]) break;
            number = number === 12 ? 1 : number + 1;
            if (number === 1) year++;
        }
    }

    const perWeekday = [0, 0, 0, 0, 0, 0, 0];
    // getUTCDay starts on Sunday; we start on Monday.
    for (const sighting of selection) perWeekday[(new Date(sighting.date).getUTCDay() + 6) % 7]++;

    const index = indexSpecies(dataset);
    return {
        sightings: selection.length,
        species: countSpecies(selection, index),
        areas: new Set(selection.map((w) => areas.get(w.locationId)?.area ?? w.locationId)).size,
        days: new Set(selection.map((w) => w.date)).size,
        topSpecies: speciesList(dataset, selection).filter((row) => !row.hybrid).slice(0, top),
        perMonth,
        perWeekday,
        growth: growth(selection, index, perMonth.map((row) => row.month)),
    };
}

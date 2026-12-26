/** The filters that work on every page at once. */
import type { Dataset, Sighting } from "../models/types";
import { indexSpecies } from "./species";

export interface Filters {
    /** Species key, or empty. */
    species: string;
    family: string;
    /** YYYY-MM-DD, or empty. */
    from: string;
    to: string;
    area: string;
    /** A full location name, or empty. */
    location: string;
}

export const NO_FILTERS: Readonly<Filters> = { species: "", family: "", from: "", to: "", area: "", location: "" };

export function applyFilters(dataset: Dataset, filters: Filters): Sighting[] {
    const species = indexSpecies(dataset);
    const areas = new Map(dataset.locations.map((location) => [location.id, location.area]));
    return dataset.sightings.filter((sighting) => {
        const group = species.of(sighting);
        return (
            (!filters.species || group.key === filters.species) &&
            (!filters.family || group.family === filters.family) &&
            (!filters.from || sighting.date >= filters.from) &&
            (!filters.to || (sighting.date !== "" && sighting.date <= filters.to)) &&
            (!filters.area || areas.get(sighting.locationId) === filters.area) &&
            (!filters.location || sighting.locationId === filters.location)
        );
    });
}

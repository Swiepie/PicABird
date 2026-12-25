/** A small, varied choice of photos: different species and days. */
import type { Dataset, Photo, Sighting } from "../models/types";
import { chronological, indexSpecies, type SpeciesGroup } from "./species";

export interface PickedPhoto {
    photo: Photo;
    date: string;
    species: SpeciesGroup;
}

/**
 * Takes one photo of every species in turn, the most recent first, and
 * prefers a day that has not been used yet.
 */
export function pickPhotos(dataset: Dataset, selection: Sighting[], max = 8): PickedPhoto[] {
    const species = indexSpecies(dataset);
    const byId = new Map(selection.map((sighting) => [sighting.id, sighting]));
    const perSpecies = new Map<string, PickedPhoto[]>();
    const newestFirst = dataset.photos
        .flatMap((photo) => {
            const sighting = byId.get(photo.sightingId);
            return sighting ? [{ photo, date: sighting.date, species: species.of(sighting) }] : [];
        })
        .sort((a, b) => b.date.localeCompare(a.date) || a.photo.id - b.photo.id);
    for (const photo of newestFirst) {
        const list = perSpecies.get(photo.species.key) ?? [];
        perSpecies.set(photo.species.key, list);
        list.push(photo);
    }

    const picked: PickedPhoto[] = [];
    const dates = new Set<string>();
    while (picked.length < max && [...perSpecies.values()].some((list) => list.length > 0)) {
        for (const list of perSpecies.values()) {
            if (picked.length === max) break;
            const fresh = list.findIndex((photo) => !dates.has(photo.date));
            const [photo] = list.splice(Math.max(fresh, 0), 1);
            if (!photo) continue;
            picked.push(photo);
            dates.add(photo.date);
        }
    }
    return picked;
}

export interface DatedPhoto extends PickedPhoto {
    area: string;
}

/** All photos of the chosen sightings, by date and time. */
export function allPhotos(dataset: Dataset, selection: Sighting[], oldestFirst = false): DatedPhoto[] {
    const species = indexSpecies(dataset);
    const areas = new Map(dataset.locations.map((location) => [location.id, location.area]));
    const byId = new Map(selection.map((sighting) => [sighting.id, sighting]));
    const direction = oldestFirst ? 1 : -1;
    return dataset.photos
        .flatMap((photo) => {
            const sighting = byId.get(photo.sightingId);
            return sighting ? [{ photo, sighting }] : [];
        })
        .sort((a, b) => direction * (chronological(a.sighting, b.sighting) || a.photo.id - b.photo.id))
        .map(({ photo, sighting }) => ({
            photo,
            date: sighting.date,
            species: species.of(sighting),
            area: areas.get(sighting.locationId) ?? sighting.locationId,
        }));
}

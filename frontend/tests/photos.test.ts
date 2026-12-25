import { describe, expect, it } from "vitest";
import type { Dataset } from "../ts/models/types";
import { applyFilters, NO_FILTERS } from "../ts/stats/filter";
import { allPhotos, pickPhotos } from "../ts/stats/photos";

/** Per sighting: species and date. Every sighting has one photo. */
function datasetWith(rows: [string, string][]): Dataset {
    return {
        species: [...new Set(rows.map(([species]) => species))].map((id) => ({
            id, name: id, family: "", hybrid: false,
        })),
        locations: [],
        sightings: rows.map(([speciesId, date], i) => ({
            id: i + 1, speciesId, locationId: "x", date, time: "", count: 1, lat: 51, lng: 4,
        })),
        photos: rows.map((_, i) => ({ id: i + 1, sightingId: i + 1, small: "", large: "", page: "", good: true, heart: false, key: "" })),
    };
}

describe("photo choice", () => {
    const dataset = datasetWith([
        ["A a", "2025-03-01"], ["A a", "2025-03-01"], ["A a", "2025-02-01"],
        ["B b", "2025-03-01"], ["B b", "2025-01-01"],
    ]);
    const picked = (max: number) => pickPhotos(dataset, dataset.sightings, max).map((p) => [p.species.key, p.date]);

    it("alternates species and days", () => {
        expect(picked(3)).toEqual([["A a", "2025-03-01"], ["B b", "2025-01-01"], ["A a", "2025-02-01"]]);
    });

    it("never gives more than there are", () => {
        expect(picked(20)).toHaveLength(5);
        expect(pickPhotos(dataset, [], 8)).toEqual([]);
    });
});

describe("all photos", () => {
    const dataset = datasetWith([["A a", "2025-02-01"], ["B b", "2025-03-01"], ["A a", "2025-01-01"]]);

    it("are sorted by date, in both directions", () => {
        const dates = (oldestFirst: boolean) => allPhotos(dataset, dataset.sightings, oldestFirst).map((p) => p.date);
        expect(dates(false)).toEqual(["2025-03-01", "2025-02-01", "2025-01-01"]);
        expect(dates(true)).toEqual(["2025-01-01", "2025-02-01", "2025-03-01"]);
    });

    it("follow the selection", () => {
        expect(allPhotos(dataset, [dataset.sightings[1]]).map((p) => p.species.key)).toEqual(["B b"]);
    });

    it("also have a place for a photo without a sighting or a date", () => {
        const mixed = datasetWith([["A a", "2025-02-01"], ["B b", ""]]);
        mixed.sightings[1].locationId = "";
        expect(allPhotos(mixed, applyFilters(mixed, { ...NO_FILTERS })).map((p) => [p.date, p.area])).toEqual([["2025-02-01", "x"], ["", ""]]);
        expect(applyFilters(mixed, { ...NO_FILTERS, to: "2025-12-31" })).toHaveLength(1);
        expect(applyFilters(mixed, { ...NO_FILTERS, location: "x" })).toHaveLength(1);
    });
});

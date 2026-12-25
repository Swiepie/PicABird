import { describe, expect, it } from "vitest";
import type { Dataset, Sighting } from "../ts/models/types";
import { applyFilters, NO_FILTERS } from "../ts/stats/filter";
import { compareAreas } from "../ts/stats/locations";
import { overview } from "../ts/stats/overview";
import { speciesList } from "../ts/stats/speciesList";

const species = (name: string, id: string, family = "Eenden", hybrid = false) => ({ id, name, family, hybrid });

const location = (area: string, subarea = "") => ({
    id: subarea ? `${area} - ${subarea}` : area, area, subarea,
});

const sighting = (id: number, date: string, speciesId: string, locationId: string, time = ""): Sighting => ({
    id, date, speciesId, locationId, time, count: 5, lat: 51, lng: 4,
});

const dataset: Dataset = {
    species: [
        species("Wintertaling", "Anas crecca"),
        species("Merel", "Turdus merula", "Lijsters"),
        species("Hybride gans", "Anser anser x Branta canadensis", "Eenden", true),
    ],
    locations: [location("Bos", "Noord"), location("Bos", "Zuid"), location("Plas")],
    sightings: [
        sighting(1, "2025-01-05", "Turdus merula", "Plas", "10:00"),
        sighting(2, "2025-01-05", "Turdus merula", "Bos - Noord", "09:00"),
        sighting(3, "2025-01-05", "Anas crecca", "Bos - Zuid"),
        sighting(4, "2025-03-01", "Anas crecca", "Plas"),
        sighting(5, "2025-03-01", "Anser anser x Branta canadensis", "Plas"),
        sighting(6, "2025-03-02", "Turdus merula", "Bos - Noord"),
    ],
    photos: [{ id: 9, sightingId: 6, small: "", large: "", page: "", good: true, heart: false, key: "" }],
};
const all = dataset.sightings;
const ids = (rows: Sighting[]) => rows.map((w) => w.id);

describe("filters", () => {
    it("picks all sightings of a species", () => {
        expect(ids(applyFilters(dataset, { ...NO_FILTERS, species: "Anas crecca" }))).toEqual([3, 4]);
    });

    it("combines family, period and area", () => {
        const filters = { ...NO_FILTERS, family: "Lijsters", from: "2025-01-05", to: "2025-03-01", area: "Bos" };
        expect(ids(applyFilters(dataset, filters))).toEqual([2]);
    });

    it("can filter on one sub-area", () => {
        expect(ids(applyFilters(dataset, { ...NO_FILTERS, location: "Bos - Zuid" }))).toEqual([3]);
    });
});

describe("species", () => {
    it("counts per species, with the first and last date", () => {
        const teal = speciesList(dataset, all).find((row) => row.key === "Anas crecca");
        expect(teal).toMatchObject({ name: "Wintertaling", sightings: 2, first: "2025-01-05", last: "2025-03-01" });
    });
});

describe("locations", () => {
    it("counts visits, species and new species per area and sub-area", () => {
        const bos = compareAreas(dataset, all).find((area) => area.name === "Bos");
        expect(bos).toMatchObject({ visits: 2, species: 2, newSpecies: 2, sightings: 3 });
        expect(bos?.subareas.map((part) => [part.name, part.newSpecies])).toEqual([["Noord", 1], ["Zuid", 1]]);
    });

    it("credits a new species to the earliest sighting, also when filtering", () => {
        const plas = compareAreas(dataset, applyFilters(dataset, { ...NO_FILTERS, area: "Plas" }));
        // The blackbird had already been seen in Bos at 9 that day; the hybrid does not count.
        expect(plas).toEqual([
            { name: "Plas", visits: 2, species: 2, newSpecies: 0, sightings: 3, subareas: [] },
        ]);
    });
});

describe("overview", () => {
    it("counts totals and fills in empty months", () => {
        const totals = overview(dataset, all);
        expect(totals).toMatchObject({ sightings: 6, species: 2, areas: 2, days: 3 });
        expect(totals.topSpecies.map((row) => row.name)).toEqual(["Merel", "Wintertaling"]);
        expect(totals.perMonth).toEqual([
            { month: "2025-01", sightings: 3 },
            { month: "2025-02", sightings: 0 },
            { month: "2025-03", sightings: 3 },
        ]);
    });

    it("grows the species list, without hybrids", () => {
        expect(overview(dataset, all).growth).toEqual([
            {
                month: "2025-01",
                // The blackbird came that day (09:00) before the teal, which has no time.
                added: [{ key: "Turdus merula", name: "Merel" }, { key: "Anas crecca", name: "Wintertaling" }],
                total: 2,
            },
            { month: "2025-02", added: [], total: 2 },
            { month: "2025-03", added: [], total: 2 },
        ]);
    });

    it("counts the sightings per weekday, Monday first", () => {
        // 5/1/2025 and 2/3/2025 are Sundays, 1/3/2025 is a Saturday.
        expect(overview(dataset, all).perWeekday).toEqual([0, 0, 0, 0, 0, 2, 4]);
    });

    it("is empty without sightings", () => {
        expect(overview(dataset, [])).toMatchObject({ sightings: 0, perMonth: [], topSpecies: [], growth: [] });
    });
});

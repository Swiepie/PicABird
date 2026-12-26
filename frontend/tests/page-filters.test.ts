import { describe, expect, it } from "vitest";
import { pageFilters } from "../ts/components/filters";
import { NO_FILTERS } from "../ts/stats/filter";

describe("filters of one species or place", () => {
    const usual = { ...NO_FILTERS, family: "Ducks", from: "2025-01-01" };

    it("leaves your own filters alone on an ordinary page", () => {
        expect(pageFilters("", usual)).toBeNull();
        expect(pageFilters("?p=2", usual)).toBeNull();
    });
    it("shows everything of a species", () => {
        expect(pageFilters("?s=Turdus+merula", usual)).toEqual({ ...NO_FILTERS, species: "Turdus merula" });
    });
    it("adds a place to the filters you had", () => {
        expect(pageFilters("?g=Lake", usual)).toEqual({ ...usual, area: "Lake" });
        expect(pageFilters("?l=Lake+-+Hide", usual)).toEqual({ ...usual, location: "Lake - Hide" });
    });
});

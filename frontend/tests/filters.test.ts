import { describe, expect, it } from "vitest";
import { activeCount } from "../ts/components/filters";
import { NO_FILTERS } from "../ts/stats/filter";

describe("number of active filters", () => {
    it("is zero without a choice", () => {
        expect(activeCount({ ...NO_FILTERS })).toBe(0);
    });

    it("counts from and to together as one period", () => {
        expect(activeCount({ ...NO_FILTERS, species: "turdus merula", from: "2025-01-01", to: "2025-12-31" })).toBe(2);
    });
});

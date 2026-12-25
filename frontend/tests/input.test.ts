import { describe, expect, it } from "vitest";
import { matchChoices } from "../ts/components/combobox";
import { parseDate, toInputDate, wholeYear } from "../ts/stats/dates";

describe("typed dates", () => {
    it("reads a day, month or year", () => {
        expect(parseDate("3/5/2025", false)).toBe("2025-05-03");
        expect(parseDate("03-05-2025", true)).toBe("2025-05-03");
        expect(parseDate("2025-05-03", false)).toBe("2025-05-03");
        expect([parseDate("2/2024", false), parseDate("2/2024", true)]).toEqual(["2024-02-01", "2024-02-29"]);
        expect([parseDate("2025", false), parseDate("2025", true)]).toEqual(["2025-01-01", "2025-12-31"]);
    });

    it("refuses what is not a date", () => {
        expect(parseDate("", false)).toBe("");
        for (const text of ["31/2/2025", "13/2025", "yesterday", "3/5/25"]) expect(parseDate(text, false)).toBeNull();
    });

    it("recognises a whole year", () => {
        expect(wholeYear("2025-01-01", "2025-12-31")).toBe("2025");
        expect(wholeYear("2025-01-01", "2025-06-30")).toBe("");
        expect(toInputDate("2025-05-03")).toBe("03/05/2025");
    });
});

describe("suggestions", () => {
    const choices = [
        { value: "a", label: "Wilde Eend", search: "Anas platyrhynchos" },
        { value: "b", label: "Krakeend", search: "Mareca strepera" },
        { value: "c", label: "Italië" },
    ];
    const found = (query: string) => matchChoices(choices, query).map((choice) => choice.value);

    it("searches every part of the name, ignoring accents", () => {
        expect(found("eend")).toEqual(["a", "b"]);
        expect(found("anas wil")).toEqual(["a"]);
        expect(found("italie")).toEqual(["c"]);
        expect(found("")).toEqual(["a", "b", "c"]);
    });
});

import { describe, expect, it } from "vitest";
import { cameFromSite } from "../ts/components/back";

describe("back button", () => {
    const origin = "https://example.github.io";

    it("only goes back in history if you came from this site", () => {
        expect(cameFromSite(`${origin}/site/species/`, origin, 2)).toBe(true);
        expect(cameFromSite("", origin, 2)).toBe(false);
        expect(cameFromSite("https://example.org/", origin, 2)).toBe(false);
        expect(cameFromSite(`${origin}.kwaad.org/`, origin, 2)).toBe(false);
        expect(cameFromSite(`${origin}/site/`, origin, 1)).toBe(false);
    });
});

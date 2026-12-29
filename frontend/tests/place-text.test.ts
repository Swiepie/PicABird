import { describe, expect, it } from "vitest";
import { findPlace, readPoint } from "../ts/components/place-text";

describe("typing a place", () => {
    it("reads coordinates from another map", () => {
        const antwerp = { lat: 51.2194, lng: 4.4025 };
        for (const text of ["51.2194, 4.4025", "51.2194 4.4025", " (51.2194,4.4025) ", "51,2194 4,4025", "51,2194; 4,4025"]) {
            expect(readPoint(text)).toEqual(antwerp);
        }
        expect(readPoint("-33.9, -18.4")).toEqual({ lat: -33.9, lng: -18.4 });
    });

    it("leaves names and half a number alone", () => {
        for (const text of ["", "Testbos", "51.2194", "51,2194", "51.2194, 4", "91.5, 4.4", "51.2, 181.5", "Kreek 1.5, 2.5"]) {
            expect(readPoint(text)).toBeNull();
        }
    });

    it("finds a place you know, also without capitals", () => {
        const known = [{ name: "Testbos - Kijkhut", lat: 51, lng: 4 }];
        expect(findPlace(known, " testbos - kijkhut")).toBe(known[0]);
        expect(findPlace(known, "Testbos")).toBeUndefined();
    });
});

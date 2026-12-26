import { describe, expect, it, vi } from "vitest";

// Leaflet needs a browser; the calculations do not.
vi.mock("leaflet", () => ({ Canvas: { extend: () => class {} } }));
const { ease, wheelLevels } = await import("../ts/components/smooth-zoom");

const wheel = (deltaY: number, more = {}) => wheelLevels({ deltaY, deltaMode: 0, ctrlKey: false, ...more });

describe("zooming the map with the wheel", () => {
    it("zooms in when you scroll up, by less than a level per notch", () => {
        expect(wheel(-100)).toBeCloseTo(0.67, 2);
        expect(wheel(100)).toBeCloseTo(-0.67, 2);
        expect(wheel(-3, { deltaMode: 1 })).toBeCloseTo(0.66, 2);
    });

    it("never jumps more than one level per event", () => {
        expect(wheel(-5000)).toBe(1);
    });

    it("follows the fingers when you pinch", () => {
        expect(wheel(-10, { ctrlKey: true })).toBeCloseTo(Math.log2(Math.exp(0.1)), 5);
    });
});

describe("the way to the new zoom", () => {
    it("is the same on a slow and a fast screen", () => {
        let fast = 8;
        for (let i = 0; i < 4; i++) fast = ease(fast, 9, 8);
        expect(fast).toBeCloseTo(ease(8, 9, 32), 10);
    });

    it("arrives exactly", () => {
        expect(ease(8, 9, 1000)).toBe(9);
    });
});

import * as L from "leaflet";

/** Pixels of scrolling for one zoom level; a notch of a mouse wheel is about 100 pixels. */
const PIXELS_PER_LEVEL = 150;
/** In this many milliseconds the map covers about two thirds of the way that is left. */
const EASE = 70;
/** The zoom ends after this many milliseconds without scrolling or pinching. */
const PAUSE = 120;
const LINE = 33;

type Wheel = Pick<WheelEvent, "deltaY" | "deltaMode" | "ctrlKey">;
/** Pinching on a trackpad, in the window on a Mac. */
type GestureEvent = MouseEvent & { scale: number };
/** Leaflet zooms like this itself while you pinch on a touchscreen, but does not name these in its types. */
type Inside = L.Map & {
    _animatingZoom?: boolean;
    _stop(): void;
    _moveStart(zoomChanged: boolean): void;
    _move(center: L.LatLng, zoom: number, data: { pinch: boolean }): void;
    _moveEnd(zoomChanged: boolean): void;
};

/** How many zoom levels one wheel event is worth. */
export function wheelLevels({ deltaY, deltaMode, ctrlKey }: Wheel): number {
    // Pinching on a trackpad arrives as scrolling with Ctrl, with small steps; the map then follows your fingers.
    if (ctrlKey) return -Math.max(-25, Math.min(25, deltaY)) / 100 / Math.LN2;
    const pixels = deltaMode === 0 ? deltaY : deltaY * LINE;
    return -Math.max(-PIXELS_PER_LEVEL, Math.min(PIXELS_PER_LEVEL, pixels)) / PIXELS_PER_LEVEL;
}

/** The zoom after `time` milliseconds on the way to `goal`; does not depend on how fast the screen is. */
export function ease(zoom: number, goal: number, time: number): number {
    const next = goal + (zoom - goal) * Math.exp(-time / EASE);
    return Math.abs(goal - next) < 0.002 ? goal : next;
}

/** Zooms along with the wheel or the trackpad instead of one whole level at a time. */
export function addSmoothZoom(map: L.Map): void {
    const inside = map as Inside;
    const container = map.getContainer();
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    const limit = (zoom: number) => Math.min(map.getMaxZoom(), Math.max(map.getMinZoom(), zoom));

    let frame = 0;
    let goal = 0;
    let direct = false;
    let lastFrame = 0;
    let lastInput = 0;
    /** What is under the mouse stays there. */
    let mouse = L.point(0, 0);
    let place = L.latLng(0, 0);

    const finish = () => {
        if (!frame) return;
        cancelAnimationFrame(frame);
        frame = 0;
        inside._moveEnd(true);
    };
    const step = (now: number) => {
        const zoom = map.getZoom();
        const next = direct || calm.matches ? goal : ease(zoom, goal, Math.max(0, now - lastFrame));
        lastFrame = now;
        if (next !== zoom) {
            const middle = map.project(place, next).subtract(mouse).add(map.getSize().divideBy(2));
            inside._move(map.unproject(middle, next), next, { pinch: true });
        } else if (performance.now() - lastInput > PAUSE) {
            finish();
            return;
        }
        frame = requestAnimationFrame(step);
    };
    const zoomTo = (wanted: number, event: MouseEvent, follow: boolean) => {
        // The buttons and a double click have an animation of their own.
        if (inside._animatingZoom) return;
        goal = limit(wanted);
        direct = follow;
        lastInput = performance.now();
        if (!frame) {
            if (goal === map.getZoom()) return;
            inside._stop();
            inside._moveStart(true);
            lastFrame = lastInput;
            frame = requestAnimationFrame(step);
        }
        mouse = map.mouseEventToContainerPoint(event);
        place = map.containerPointToLatLng(mouse);
    };

    map.scrollWheelZoom.disable();
    L.DomEvent.on(container, "wheel", (event) => {
        const wheel = event as WheelEvent;
        L.DomEvent.stop(wheel);
        const levels = wheelLevels(wheel);
        if (!levels) return;
        const zoom = map.getZoom();
        // Scrolling back turns around at once.
        const from = frame && Math.sign(goal - zoom) !== -Math.sign(levels) ? goal : zoom;
        zoomTo(from + levels, wheel, wheel.ctrlKey);
    });

    // A Mac sends pinching as a gesture. On a touchscreen Leaflet does it.
    if ("ongesturestart" in window && navigator.maxTouchPoints === 0) {
        let before = 0;
        container.addEventListener("gesturestart", (event) => {
            event.preventDefault();
            before = map.getZoom();
        });
        container.addEventListener("gesturechange", (event) => {
            event.preventDefault();
            const gesture = event as GestureEvent;
            zoomTo(before + Math.log2(gesture.scale), gesture, true);
        });
        container.addEventListener("gestureend", (event) => event.preventDefault());
    }

    // Dragging, the buttons and the keys start from where the map is now.
    for (const type of ["pointerdown", "keydown"]) container.addEventListener(type, finish, { capture: true });
}

type Drawing = {
    _map: L.Map;
    /** The zoom of the last time everything was drawn. */
    _zoom: number;
    _postponeUpdatePaths: boolean;
    _reset(): void;
    _updateTransform(center: L.LatLng, zoom: number): void;
};

/** Draws the points again while zooming, so they keep their size and the edges do not stay empty. */
export const SharpCanvas = L.Canvas.extend({
    _onZoom(this: Drawing) {
        const zoom = this._map.getZoom();
        const scale = this._map.getZoomScale(zoom, this._zoom);
        // A difference of up to 10% is not visible, and fits in the edge that Leaflet draws around the map.
        if (scale > 0.9 && scale < 1.1) {
            this._updateTransform(this._map.getCenter(), zoom);
            return;
        }
        // Leaflet does the same when it jumps to another place: everything is drawn once.
        this._postponeUpdatePaths = true;
        this._reset();
    },
}) as unknown as new (options?: L.RendererOptions) => L.Canvas;

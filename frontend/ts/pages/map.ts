import * as L from "leaflet";
import { MarkerClusterGroup } from "leaflet.markercluster";
import { element, formatNumber } from "../components/dom";
import { startPage } from "../components/page";
import { popupBuilder } from "../components/popup";
import { addSmoothZoom, SharpCanvas } from "../components/smooth-zoom";
import { tr } from "../language";
import type { Sighting } from "../models/types";

const GROUP_KEY = "map-group";
const VIEW_KEY = `map-view:${window.location.search}`;

/** From app.js: are you back on a page where you were before? */
declare const returned: unknown;

const groupToggle = element<HTMLInputElement>("group-points");
groupToggle.checked = localStorage.getItem(GROUP_KEY) !== "no";

/** A sighting you entered yourself only has a place on the map if its photo has one. */
type Point = Sighting & { lat: number; lng: number };
const hasPlace = (w: Sighting): w is Point => w.lat !== null && w.lng !== null;

let map: L.Map | null = null;
let layer: L.Layer | null = null;
let selection: Point[] = [];
let popup: (sightings: Sighting[]) => HTMLElement;
const POPUP: L.PopupOptions = { minWidth: 200, maxWidth: 260, maxHeight: 320 };
/** After a filter change the map zooms to what is left. */
let shown = "";

function clusterLayer(points: Point[]): L.Layer {
    const dot = L.divIcon({ className: "dot", iconSize: [16, 16] });
    const group = new MarkerClusterGroup({
        animate: true,
        animationDuration: 150,
        showCoverageOnHover: false,
        maxClusterRadius: 50,
        iconCreateFunction: (cluster) => {
            const count = cluster.getChildCount();
            const size = count < 10 ? 28 : count < 100 ? 34 : 42;
            return L.divIcon({ html: formatNumber(count), className: "cluster", iconSize: [size, size] });
        },
    });
    group.addLayers(points.map((w) => L.marker([w.lat, w.lng], { icon: dot }).bindPopup(() => popup([w]), POPUP)));
    // The types of the plugin are written for Leaflet 2; it also works with 1.9.
    return group as unknown as L.Layer;
}

function pointLayer(points: Point[]): L.Layer {
    // On a canvas the map stays smooth even with thousands of points.
    const color = getComputedStyle(document.documentElement).getPropertyValue("--marker").trim();
    const renderer = new SharpCanvas({ tolerance: 4 });
    // Sightings at exactly the same place share one point and one popup.
    const places = new Map<string, Point[]>();
    for (const w of points) {
        const key = `${w.lat},${w.lng}`;
        const list = places.get(key) ?? [];
        places.set(key, list);
        list.push(w);
    }
    return L.layerGroup(
        [...places.values()].map((list) =>
            L.circleMarker([list[0].lat, list[0].lng], {
                renderer,
                radius: 6,
                color: "#ffffff",
                weight: 1.5,
                fillColor: color,
                fillOpacity: 0.85,
            }).bindPopup(() => popup(list), POPUP),
        ),
    );
}

const ICON = (path: string) =>
    `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`;
const EXPAND = ICON("M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5");
const SHRINK = ICON("M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5");

/** Full screen; where the browser cannot do that (iPhone), the map fills the window. */
function addFullscreenButton(target: L.Map): void {
    const container = target.getContainer();
    const button = document.createElement("a");
    button.href = "#";
    button.setAttribute("role", "button");

    const update = () => {
        const full = document.fullscreenElement === container || container.classList.contains("full");
        const label = full ? tr("Exit full screen") : tr("Full screen");
        button.innerHTML = full ? SHRINK : EXPAND;
        button.title = label;
        button.setAttribute("aria-label", label);
        target.invalidateSize();
    };
    const toggle = async () => {
        if (document.fullscreenElement) await document.exitFullscreen();
        else if (container.classList.contains("full")) container.classList.remove("full");
        else if (container.requestFullscreen) await container.requestFullscreen();
        else container.classList.add("full");
        update();
    };

    L.DomEvent.on(button, "click", (event) => {
        L.DomEvent.stop(event);
        void toggle();
    });
    document.addEventListener("fullscreenchange", update);
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && container.classList.contains("full")) void toggle();
    });

    const control = new L.Control({ position: "topleft" });
    control.onAdd = () => {
        const bar = L.DomUtil.create("div", "leaflet-bar fullscreen");
        bar.append(button);
        return bar;
    };
    control.addTo(target);
    update();
}

function createMap(): L.Map {
    const street = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        // For the dark view in map.css.
        className: "street-tiles",
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    });
    const created = L.map("map", { layers: [street], zoomControl: false });
    L.control.zoom({ zoomInTitle: tr("Zoom in"), zoomOutTitle: tr("Zoom out") }).addTo(created);
    addFullscreenButton(created);
    addSmoothZoom(created);
    created.setView([50.85, 4.35], 8);
    return created;
}

function draw(): void {
    map ??= createMap();
    const key = selection.map((w) => w.id).join();
    const last = shown === "" && returned ? JSON.parse(sessionStorage.getItem(VIEW_KEY) ?? "null") : null;
    if (last?.shown === key) {
        // Exactly as you left it, also in between two whole levels.
        const { zoomSnap } = map.options;
        map.options.zoomSnap = 0;
        map.setView(last.center, last.zoom, { animate: false });
        map.options.zoomSnap = zoomSnap;
    } else if (key !== shown && selection.length > 0) {
        const bounds = L.latLngBounds(selection.map((w) => [w.lat, w.lng] as L.LatLngTuple));
        map.fitBounds(bounds, { padding: [24, 24], maxZoom: 15, animate: false });
    }
    shown = key;

    layer?.remove();
    layer = groupToggle.checked ? clusterLayer(selection) : pointLayer(selection);
    layer.addTo(map);
}

groupToggle.addEventListener("change", () => {
    localStorage.setItem(GROUP_KEY, groupToggle.checked ? "yes" : "no");
    draw();
});

// Back from a species or a photo, you see the same part of the map.
window.addEventListener("pagehide", () => {
    if (map) sessionStorage.setItem(VIEW_KEY, JSON.stringify({ shown, center: map.getCenter(), zoom: map.getZoom() }));
});

startPage({
    render: (dataset, next) => {
        popup = popupBuilder(dataset);
        selection = next.filter(hasPlace);
        draw();
    },
});

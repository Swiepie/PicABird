/** The street map of OpenStreetMap, with buttons to zoom. */
import * as L from "leaflet";
import { tr } from "../language";

export function streetMap(container: string | HTMLElement, options: L.MapOptions = {}): L.Map {
    const street = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        // For the dark view in map.css.
        className: "street-tiles",
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    });
    const map = L.map(container, { layers: [street], zoomControl: false, ...options });
    L.control.zoom({ zoomInTitle: tr("Zoom in"), zoomOutTitle: tr("Zoom out") }).addTo(map);
    return map;
}

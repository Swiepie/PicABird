/** The window for choosing where photos were taken: on the map, by the name of a place you know, or with coordinates. */
import * as L from "leaflet";
import { h } from "../components/dom";
import { findPlace, type Place, readPoint } from "../components/place-text";
import { addSmoothZoom, SharpCanvas } from "../components/smooth-zoom";
import { streetMap } from "../components/street-map";
import { tr, trn } from "../language";

interface Now {
    count: number;
    /** Every photo is at the one place in `places`. */
    same: boolean;
    places: Place[];
    /** You chose the place of at least one of them yourself. */
    chosen: boolean;
    known: Place[];
    /** Where you were around that day. */
    near: [number, number] | null;
}
type Messages = [string, string][];

/** From app.js. */
declare function closeOnEscape(event: KeyboardEvent, dialog: HTMLDialogElement): void;

const CLOSE_BY = 15; // the zoom for one place
/** In metres; further away, the name of the place you know no longer fits. */
const SAME_PLACE = 3000;
const PIN = `<svg viewBox="0 0 24 24" width="36" height="36" aria-hidden="true"><path fill="currentColor" stroke="#fff" stroke-width="1.5" d="M12 1.5a7.5 7.5 0 0 0-7.5 7.5c0 5.4 7.5 13.5 7.5 13.5S19.5 14.4 19.5 9A7.5 7.5 0 0 0 12 1.5z"/><circle cx="12" cy="9" r="2.75" fill="#fff"/></svg>`;

const post = async <T>(url: string, body: Record<string, string>): Promise<T> => {
    const response = await fetch(url, { method: "POST", body: new URLSearchParams(body) });
    if (!response.ok) throw new Error(String(response.status));
    return response.json() as Promise<T>;
};

/** `keys`: "p12" on your computer, "t7" in a trip. Those that are only online ("o501") do not count. */
export async function choosePlace(url: string, keys: string[], onSaved: (messages: Messages) => void): Promise<void> {
    const photos = keys.join();
    const now = await post<Now>(`${url}/now`, { keys: photos });

    const input = h("input", { name: "name", autocomplete: "off", list: "known-places", placeholder: tr("Name of the place, or coordinates") });
    const container = h("div", { class: "place-map" });
    const problem = h("p", { class: "message error", role: "status", hidden: "" });
    const cancel = h("button", { type: "button", class: "button plain" }, tr("Cancel"));
    const forget = h("button", { type: "button", class: "link", title: tr("Then the place stored in the photo or that of the sighting counts again") }, tr("Remove the location you chose"));
    forget.hidden = !now.chosen;
    const save = h("button", { class: "button" }, tr("Save"));
    const count = trn(now.count, "{count} photo", "{count} photos", { count: now.count });
    const form = h("form", {},
        h("h2", {}, now.count === 1 ? tr("Where was this photo taken?") : tr("Where were these {photos} taken?", { photos: count })),
        h("p", { class: "muted" }, tr("Click on the map, or type a place where you have been before. The location also goes in the JPG and its RAW file.")),
        ...(now.places.length > 1 ? [h("p", { class: "muted" }, tr("These photos are at different places now. They all get the place you choose."))] : []),
        ...(keys.length > now.count ? [h("p", { class: "muted" }, tr("Photos that are only online stay as they are."))] : []),
        h("label", {}, tr("Location"), input),
        h("datalist", { id: "known-places" }, ...now.known.map((place) => h("option", { value: place.name }))),
        container, problem,
        h("div", { class: "row" }, forget, cancel, save));
    const dialog = h("dialog", { class: "ask place", "aria-label": tr("Location") }, form);

    const say = (text: string) => {
        problem.textContent = text;
        problem.hidden = !text;
    };
    let pin: L.Marker | null = null;
    /** The place you know that the name in the field comes from. */
    let from: Place | null = null;
    let map: L.Map;

    const put = (point: L.LatLngExpression, look = false) => {
        say("");
        save.disabled = now.count === 0;
        if (pin) pin.setLatLng(point);
        else {
            pin = L.marker(point, { draggable: true, icon: L.divIcon({ className: "place-pin", html: PIN, iconSize: [36, 36], iconAnchor: [18, 34] }) })
                .on("dragend", () => pin && moved(pin.getLatLng()))
                .addTo(map);
        }
        if (look) map.setView(point, Math.max(map.getZoom(), CLOSE_BY - 1), { animate: false });
    };
    /** You chose another point on the map. */
    const moved = (point: L.LatLng) => {
        put(point);
        if (readPoint(input.value) || (from && map.distance(from, point) > SAME_PLACE)) {
            input.value = "";
            from = null;
        }
    };
    const choose = (place: Place) => {
        input.value = place.name;
        from = place;
        put(place);
    };

    input.addEventListener("input", () => {
        const place = findPlace(now.known, input.value);
        const point = place ?? readPoint(input.value);
        from = place ?? null;
        if (point) put(point, true);
    });
    save.disabled = true;

    let saving = false;
    const send = async (body: Record<string, string>) => {
        if (saving) return;
        saving = true;
        const label = save.textContent;
        save.textContent = tr("Saving…"); // large files can take a while
        save.disabled = cancel.disabled = forget.disabled = true;
        try {
            const answer = await post<{ problem: string; messages: Messages }>(url, { keys: photos, ...body });
            if (answer.problem) return say(answer.problem);
            dialog.close();
            onSaved(answer.messages);
        } catch {
            say(tr("Saving failed. Restart the app."));
        } finally {
            saving = false;
            save.textContent = label;
            save.disabled = cancel.disabled = forget.disabled = false;
        }
    };
    form.addEventListener("submit", (event) => {
        event.preventDefault();
        if (!pin || save.disabled) return;
        const { lat, lng } = pin.getLatLng().wrap();
        void send({ lat: String(lat), lng: String(lng), name: readPoint(input.value) ? "" : (from?.name ?? input.value) });
    });
    forget.addEventListener("click", () => void send({ forget: "1" }));
    cancel.addEventListener("click", () => dialog.close());
    dialog.addEventListener("keydown", (event) => {
        closeOnEscape(event, dialog);
        // The page or the large photo behind it must not react too.
        event.stopPropagation();
    });
    // While saving you can no longer cancel.
    dialog.addEventListener("cancel", (event) => saving && event.preventDefault());
    dialog.addEventListener("close", () => {
        map.remove();
        dialog.remove();
    });

    (document.fullscreenElement ?? document.body).append(dialog);
    dialog.showModal();

    map = streetMap(container, { doubleClickZoom: false });
    addSmoothZoom(map);
    const [first] = now.places;
    const middle = first ?? (now.near && { lat: now.near[0], lng: now.near[1] });
    map.setView(middle ?? [50.85, 4.35], first ? CLOSE_BY : middle ? 12 : 8, { animate: false });
    if (now.places.length > 1) {
        map.fitBounds(L.latLngBounds(now.places.map(({ lat, lng }) => [lat, lng] as L.LatLngTuple)), { padding: [32, 32], maxZoom: CLOSE_BY, animate: false });
    }
    const color = getComputedStyle(document.documentElement).getPropertyValue("--marker").trim();
    const renderer = new SharpCanvas({ tolerance: 4 });
    for (const place of now.known) {
        L.circleMarker(place, { renderer, radius: 6, color: "#ffffff", weight: 1.5, fillColor: color, fillOpacity: 0.7, bubblingMouseEvents: false })
            .bindTooltip(document.createTextNode(place.name) as unknown as HTMLElement)
            .on("click", () => choose(place))
            .addTo(map);
    }
    map.on("click", ({ latlng }) => moved(latlng));
    if (now.same) {
        input.value = first.name;
        from = first.name ? first : null;
        put(first);
    }
    if (now.count === 0) say(tr("That only works with photos that are on your computer."));
    input.focus();
}

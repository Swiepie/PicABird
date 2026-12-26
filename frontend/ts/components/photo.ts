/** Small photos that open large, in the same view as the rest of the app (viewer.js). */
import { tr } from "../language";
import type { Photo } from "../models/types";
import { h } from "./dom";

export interface Picture {
    photo: Photo;
    /** Shown below the large photo and used as its description. */
    caption: string;
}

interface ViewerItem {
    small: string;
    large: string;
    caption: string;
    page: string;
    pageLabel: string;
    heart: string;
    hearted: boolean;
    /** Only for photos on the computer. */
    good?: "0" | "1";
}

declare global {
    interface Window {
        openViewer(items: ViewerItem[], start: number, onClose?: (index: number) => void): void;
    }
}

const isOnline = (photo: Photo): boolean => photo.page.startsWith("https:");

const HEART =
    '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 20.5 4.2 12.7a5 5 0 0 1 7.1-7.1l.7.7.7-.7a5 5 0 0 1 7.1 7.1z"/></svg>';

/** The heart in the corner of a photo; app.js does the rest. */
export function heartButton(photo: Photo): HTMLElement {
    const button = h("button", {
        type: "button",
        class: "heart",
        "data-heart": photo.key,
        "aria-pressed": String(photo.heart),
        "aria-label": tr("Heart"),
    });
    button.innerHTML = HEART;
    return button;
}

/** Keeps the data up to date when a heart or a star changes. */
export function followChanges(photos: Photo[]): void {
    const byKey = new Map(photos.map((photo) => [photo.key, photo]));
    for (const [type, field] of [["heart", "heart"], ["good", "good"]] as const) {
        document.addEventListener(type, (event) => {
            const { key, on } = (event as CustomEvent<{ key: string; on: boolean }>).detail;
            const photo = byKey.get(key);
            if (photo) photo[field] = on;
        });
    }
}

/** The small image; a click opens the large view with the whole series. */
export function thumbnail(pictures: Picture[], index: number): HTMLElement {
    const { photo, caption } = pictures[index];
    const image = h("img", { src: photo.small, alt: caption, loading: "lazy" });
    const button = h("button", { type: "button", class: "thumb", "aria-label": tr("Enlarge photo: {name}", { name: caption }) }, image);
    if (!isOnline(photo)) button.dataset.good = photo.good ? "1" : "0";
    image.addEventListener("error", () => {
        const link = h("a", { href: photo.page, class: "no-photo" }, tr("Open photo"));
        if (isOnline(photo)) Object.assign(link, { target: "_blank", rel: "noopener noreferrer" });
        button.replaceWith(link);
    });
    button.addEventListener("click", () => {
        const items = pictures.map(({ photo, caption }) => ({
            small: photo.small,
            large: photo.large,
            caption,
            page: photo.page,
            pageLabel: isOnline(photo) ? tr("View online") : tr("Compare"),
            heart: photo.key,
            hearted: photo.heart,
            good: isOnline(photo) ? undefined : photo.good ? ("1" as const) : ("0" as const),
        }));
        // If you browsed on, you come back at the photo you saw last.
        const places = button.closest("ul")?.children;
        window.openViewer(items, index, (last) => {
            const place = places?.[last];
            if (place) document.dispatchEvent(new CustomEvent("fill", { detail: [place] }));
            (place?.querySelector<HTMLElement>(".thumb, .no-photo") ?? button).focus();
        });
    });
    return button;
}

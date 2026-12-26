/** All photos in the list #photos, also with tens of thousands.
 *
 * Every photo gets its place and its tick right away, so the scrollbar is right and you can choose them all. The rest
 * of a photo only comes when it is nearly in view: with everything at once, the page is slow to open and to leave.
 */
import { tr } from "../language";
import type { Photo } from "../models/types";
import { element, h } from "./dom";
import { heartButton, type Picture, thumbnail } from "./photo";

/** Enough to fill the window, so you never see the page empty first. */
const FIRST = 60;
/** These are always in view, so their images do not wait until the page is drawn. */
const AT_ONCE = 12;

export interface GalleryItem extends Picture {
    /** Shown below the thumbnail; only made when the photo is nearly in view. */
    below: () => (Node | string)[];
}

/** The rest of a photo that only has its place yet. */
const later = new WeakMap<Element, () => void>();

let near: IntersectionObserver | undefined;

function fill(places: Iterable<Element>): void {
    for (const place of places) {
        later.get(place)?.();
        later.delete(place);
        near?.unobserve(place);
    }
}

/** A photo can become a line higher than its empty place was. What you are looking at stays where it is. */
function fillNearby(list: HTMLElement, places: Element[]): void {
    if (places.length === 0) return;
    const looking = [...document.elementsFromPoint(list.getBoundingClientRect().left + 20, innerHeight / 2)]
        .find((found) => found.parentElement === list);
    const before = looking?.getBoundingClientRect().top ?? 0;
    fill(places);
    const by = looking && scrollY > 0 ? looking.getBoundingClientRect().top - before : 0;
    if (by) scrollBy(0, by);
    document.dispatchEvent(new CustomEvent("filled", { detail: by }));
}

/** For choosing photos together (select.js); only appears when you are selecting. */
function selectBox({ key }: Photo): HTMLElement {
    return h("input", {
        type: "checkbox",
        class: "select",
        name: key.startsWith("o") ? "online" : "photo",
        value: key.slice(1),
        form: "together",
        autocomplete: "off",
        "aria-label": tr("Select"),
    });
}

// Whoever needs whole photos that are not in view, such as the viewer when you close it, asks for them.
document.addEventListener("fill", (event) => fill((event as CustomEvent<Element[]>).detail));

export function showGallery(items: GalleryItem[]): void {
    const list = element("photos");
    near?.disconnect();
    const places = items.map((item, i) => {
        const place = h("li", { class: "later" }, selectBox(item.photo));
        later.set(place, () => {
            place.classList.remove("later");
            place.append(thumbnail(items, i), heartButton(item.photo), h("div", {}, ...item.below()));
        });
        return place;
    });
    fill(places.slice(0, FIRST));
    for (const image of places.slice(0, AT_ONCE).flatMap((place) => [...place.querySelectorAll("img")])) image.loading = "eager";
    list.replaceChildren(...places);
    near = new IntersectionObserver(
        (seen) => fillNearby(list, seen.filter((entry) => entry.isIntersecting).map((entry) => entry.target)),
        { rootMargin: "100%" },
    );
    for (const place of places.slice(FIRST)) near.observe(place);
}

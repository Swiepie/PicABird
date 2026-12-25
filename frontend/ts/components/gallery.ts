/** All photos in the list #photos. An image only loads when it is nearly in view. */
import { tr } from "../language";
import type { Photo } from "../models/types";
import { element, h } from "./dom";
import { heartButton, type Picture, thumbnail } from "./photo";

/** This many photos at a time, so the page responds at once even with thousands. */
const AT_ONCE = 200;

export interface GalleryItem extends Picture {
    /** Shown below the thumbnail. */
    below: (Node | string)[];
}

let latest = 0;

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

export function showGallery(items: GalleryItem[]): void {
    const list = element("photos");
    const mine = ++latest;
    const add = (from: number) => {
        // Another filter chosen in the meantime? Then this list is no longer needed.
        if (mine !== latest) return;
        const next = items.slice(from, from + AT_ONCE);
        list.append(
            ...next.map((item, i) => h("li", {}, selectBox(item.photo), thumbnail(items, from + i), heartButton(item.photo), h("div", {}, ...item.below))),
        );
        if (from + AT_ONCE < items.length) setTimeout(() => add(from + AT_ONCE));
    };
    list.replaceChildren();
    add(0);
}

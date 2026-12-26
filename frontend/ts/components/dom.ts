/** Small helpers to build the page and show numbers. */
import { locale, trn } from "../language";

export function element<T extends HTMLElement = HTMLElement>(id: string): T {
    const found = document.getElementById(id);
    if (!found) throw new Error(`Element #${id} missing`);
    return found as T;
}

/** Creates an element; text always goes into the page as text, never as HTML. */
export function h<K extends keyof HTMLElementTagNameMap>(
    tag: K,
    attributes: Record<string, string> = {},
    ...children: (Node | string)[]
): HTMLElementTagNameMap[K] {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    node.append(...children);
    return node;
}

export const formatNumber = (value: number): string => value.toLocaleString(locale());

/** "1 sighting", "2 sightings". */
export const sightings = (count: number): string => 
    trn(count, "{count} sighting", "{count} sightings", { count: formatNumber(count) });

/** Writing a date is slow, and with thousands of photos the same days come back often. */
const dates = new Map<string, string>();
let writer: Intl.DateTimeFormat | undefined;

/** "2025-03-02" becomes "2 Mar 2025". */
export function formatDate(iso: string): string {
    let text = dates.get(iso);
    if (!text) {
        writer ??= new Intl.DateTimeFormat(locale(), { day: "numeric", month: "short", year: "numeric" });
        const day = new Date(iso);
        text = Number.isNaN(day.getTime()) ? iso : writer.format(day);
        dates.set(iso, text);
    }
    return text;
}

export function formatMonth(month: string): string {
    return new Date(`${month}-01`).toLocaleDateString(locale(), { month: "short", year: "numeric" });
}

export function statTiles(container: HTMLElement, stats: [string, number][]): void {
    container.replaceChildren(
        ...stats.map(([label, value]) => h("div", {}, h("dt", {}, label), h("dd", {}, formatNumber(value)))),
    );
}

/** Link to the species page. */
export function speciesLink(key: string, name: string): HTMLAnchorElement {
    const base = document.body.dataset.speciesUrl ?? "/species/";
    return h("a", { href: `${base}?s=${encodeURIComponent(key)}` }, name);
}

/** Link to the page of an area (g) or of one sub-area (l). */
export function locationLink(place: { g: string } | { l: string }, name: string): HTMLAnchorElement {
    const base = document.body.dataset.locationUrl ?? "/location/";
    return h("a", { href: `${base}?${new URLSearchParams(place)}` }, name);
}

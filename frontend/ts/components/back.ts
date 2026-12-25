/** The arrow at the top left: back to the page you came from. */
import { element } from "./dom";

/** Is the previous step in the history a page of this site? */
export function cameFromSite(referrer: string, origin: string, historyLength: number): boolean {
    return historyLength > 1 && referrer.startsWith(`${origin}/`);
}

export function setupBackLink(): void {
    element("back").addEventListener("click", (event) => {
        // Otherwise the link simply goes to the list, for anyone who opened the page directly.
        if (!cameFromSite(document.referrer, location.origin, history.length)) return;
        event.preventDefault();
        history.back();
    });
}

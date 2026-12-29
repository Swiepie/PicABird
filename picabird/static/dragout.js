// Dragging photos out of the app window, to a folder or another program. The files themselves go along (dragout.py).
// In a browser that is not possible; there a drag over the photos keeps drawing a box (select.js).
const canDragOut = "window" in document.documentElement.dataset;
let held = null; // the photo you press on, until you move or let go
let outside = false; // the computer is dragging, so the page does not get the mouse
let swallow = false; // the click that can follow after dragging

/** "p12", "o501" or "t7" for this address of an image. */
function keyOf(src) {
    const [, kind, number] = /^\/(image|online|trips\/image)\/(\d+)$/.exec(src ? new URL(src, location.href).pathname : "") ?? [];
    return kind && { image: "p", online: "o", "trips/image": "t" }[kind] + number;
}

/** The photo you can drag out from this place, or nothing. In Species you choose a bird there, and not a photo. */
function photoToDrag(target) {
    // While drawing a box, moving the preview, or zoomed in, dragging already does something else.
    if (!canDragOut || !target.closest || target.closest("[data-frame-url], .crop, .framing, .stage.zoomed")) return null;
    const image = target.closest("img") ?? target.closest(".thumb")?.querySelector("img");
    return keyOf(image?.src) ?? null;
}

/** If the photo is one of those you selected, they all go along. */
function photosToDrag(target) {
    const key = photoToDrag(target);
    const box = target.closest(".photos > li")?.querySelector(".select");
    if (!choosing() || !box?.checked) return [key];
    const kinds = { photo: "p", online: "o", trip: "t" };
    // In Photos a photo that is not in view has no image yet.
    return chosenBoxes().map((each) => keyOf(each.closest("li").querySelector("img")?.src) ?? kinds[each.name] + each.value);
}

async function dragOut(target) {
    const body = new URLSearchParams(photosToDrag(target).map((key) => ["photo", key]));
    [held, outside, swallow] = [null, true, true];
    const { problem } = await fetch(document.body.dataset.dragUrl, { method: "POST", body })
        .then((response) => response.json())
        .catch(() => ({ problem: tr("The app is not responding.") }));
    outside = false;
    if (problem) toast([["error", problem]]);
}

if (canDragOut) {
    document.addEventListener("pointerdown", (event) => {
        swallow = false;
        // With Shift you still draw a box, also when it starts on a photo.
        const drags = event.pointerType === "mouse" && event.button === 0 && !event.shiftKey && !outside && photoToDrag(event.target);
        held = drags ? { target: event.target, x: event.clientX, y: event.clientY } : null;
    }, { capture: true });
    document.addEventListener("pointermove", (event) => {
        if (!held) return;
        if (event.buttons === 0) held = null;
        else if (Math.hypot(event.clientX - held.x, event.clientY - held.y) > 6) void dragOut(held.target);
    }, { capture: true });
    for (const type of ["pointerup", "pointercancel"]) document.addEventListener(type, () => (held = null), { capture: true });
    document.addEventListener("selectstart", (event) => (held || outside) && event.preventDefault());
    // Otherwise the browser drags the small image that is on the page. base.css already prevents most of this.
    document.addEventListener("dragstart", (event) => photoToDrag(event.target) && event.preventDefault());
    document.addEventListener("click", (event) => {
        if (!swallow || event.detail === 0) return; // 0 is a key
        swallow = false;
        event.preventDefault();
        event.stopImmediatePropagation();
    }, { capture: true });
    // Your own photos do not go back into the app, for example in Add.
    for (const type of ["dragenter", "dragover", "drop"]) {
        document.addEventListener(type, (event) => {
            if (!outside) return;
            event.preventDefault();
            event.stopImmediatePropagation();
            event.dataTransfer.dropEffect = "none";
        }, { capture: true });
    }
}

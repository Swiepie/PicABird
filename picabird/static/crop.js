// Drawing a box around the bird. The box is in fractions of the photo (0 to 1).
const SMALLEST = 0.02;
const clamp = (value, low, high) => Math.min(Math.max(value, low), high);

/** Lets you draw a box on `crop` (an element exactly around the photo). `onChange` receives the box.
 *  `found` is where the app saw the bird itself: a dashed box, until you change it or draw your own. */
function boxPicker(crop, area, onChange, found = null) {
    const frame = document.createElement("div");
    frame.className = "area";
    frame.innerHTML = '<i class="nw"></i><i class="ne"></i><i class="sw"></i><i class="se"></i>';
    crop.append(frame);

    const draw = () => {
        const box = area ?? found;
        frame.hidden = !box;
        frame.classList.toggle("found", !area);
        if (!box) return;
        for (const [side, value] of [["left", box.x], ["top", box.y], ["width", box.w], ["height", box.h]]) {
            frame.style[side] = `${value * 100}%`;
        }
    };

    crop.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        event.preventDefault();
        crop.setPointerCapture(event.pointerId);
        const box = crop.getBoundingClientRect();
        const at = (e) => ({
            x: clamp((e.clientX - box.left) / box.width, 0, 1),
            y: clamp((e.clientY - box.top) / box.height, 0, 1),
        });
        const own = area;
        const before = area ?? found;
        const start = at(event);
        const corner = event.target.closest(".area i")?.className;
        const moving = !corner && event.target.closest(".area");
        // When dragging a corner, the opposite corner stays.
        const anchor = corner
            ? { x: corner.includes("w") ? before.x + before.w : before.x, y: corner.includes("n") ? before.y + before.h : before.y }
            : start;

        const move = (e) => {
            const now = at(e);
            area = moving
                ? { ...before, x: clamp(before.x + now.x - start.x, 0, 1 - before.w), y: clamp(before.y + now.y - start.y, 0, 1 - before.h) }
                : { x: Math.min(anchor.x, now.x), y: Math.min(anchor.y, now.y), w: Math.abs(now.x - anchor.x), h: Math.abs(now.y - anchor.y) };
            draw();
        };
        const stop = () => {
            crop.removeEventListener("pointermove", move);
            crop.removeEventListener("pointerup", stop);
            crop.removeEventListener("pointercancel", stop);
            // A single click is not a box.
            if (area && (area.w < SMALLEST || area.h < SMALLEST)) area = own;
            draw();
            if (area !== own) onChange(area);
        };
        crop.addEventListener("pointermove", move);
        crop.addEventListener("pointerup", stop);
        crop.addEventListener("pointercancel", stop);
    });
    draw();
    return {
        clear() {
            area = null;
            draw();
            onChange(null);
        },
        found(box) {
            found = box;
            draw();
        },
    };
}

const requests = new WeakMap();

/** Looks for the bird in the box and puts the suggestions in `result`. `others`: photos from the same series.
 *  Gives where the app found the bird itself, or null. */
async function recogniseBox(url, area, result, others = []) {
    const mine = (requests.get(result) ?? 0) + 1;
    requests.set(result, mine);
    result.classList.add("busy");
    const body = new URLSearchParams(area ?? {});
    for (const id of others) body.append("photo", id);
    let text;
    let found = null;
    try {
        const response = await fetch(url, { method: "POST", body });
        text = await response.text();
        found = JSON.parse(response.headers.get("X-Bird"));
        if (!response.ok) text = `<p class="message error">${response.status < 500 ? text : tr("Recognition failed.")}</p>`;
    } catch {
        text = `<p class="message error">${tr("The app has stopped. Start it again.")}</p>`;
    }
    // Another box drawn in the meantime? Then only the last one counts.
    if (mine !== requests.get(result)) return null;
    result.innerHTML = text;
    showKeys(result);
    result.classList.remove("busy");
    return found;
}

const SMOOTH = { duration: 180, easing: "ease-out" };
let smoothing = false; // several changes at once are one movement

/** Lets everything in Review slide and grow from where it was, instead of jumping, when `change` moves the photos.
 *  The page itself changes at once, so the next key works without waiting, and a new movement carries on halfway. */
function smoothly(group, change) {
    if (!group || smoothing || calm.matches) return change();
    const main = group.closest("main");
    const photos = [...group.querySelectorAll(".pick")];
    const extras = photos.flatMap((photo) => [...photo.querySelectorAll(":scope > :is(.links, .heart, .tick)")]);
    const others = [...group.parentElement.children].filter((other) => other !== group);
    const picture = (photo) => photo.querySelector(".crop img") ?? photo.querySelector(".thumb img");
    const measure = () => {
        const places = new Map([main, group, group.querySelector(".panel"), ...others, ...photos, ...extras].map((item) => [item, item.getBoundingClientRect()]));
        const pictures = new Map(photos.map((photo) => [photo, { box: picture(photo).getBoundingClientRect(), fit: getComputedStyle(picture(photo)).objectFit }]));
        return { places, pictures };
    };

    const before = measure();
    for (const animation of main.getAnimations({ subtree: true })) if (animation.id === "smooth") animation.cancel();
    smoothing = true;
    try {
        change();
    } finally {
        smoothing = false;
    }
    const after = measure();

    const animate = (item, frames) => item.animate(frames, { ...SMOOTH, id: "smooth" });
    const still = { x: 0, y: 0 };
    const moved = (item) => {
        const [from, to] = [before.places.get(item), after.places.get(item)];
        return from.width && to.width ? { x: from.left - to.left, y: from.top - to.top } : null;
    };
    // `along`: how far the item already moves because of what it is in.
    const slide = (item, along) => {
        const by = moved(item);
        const [x, y] = by ? [by.x - along.x, by.y - along.y] : [0, 0];
        if (Math.abs(x) > 0.5 || Math.abs(y) > 0.5) animate(item, { translate: [`${x}px ${y}px`, "0px 0px"] });
    };

    const page = moved(main);
    const card = moved(group);
    slide(main, still);
    for (const other of others) slide(other, page);
    slide(group, page);
    slide(group.querySelector(".panel"), card);

    // The card grows along. Its margin makes up for it, so the page keeps its new length and can scroll there at once.
    const [oldHeight, height] = [before.places.get(group).height, after.places.get(group).height];
    const margin = parseFloat(getComputedStyle(group).marginBottom);
    if (Math.abs(height - oldHeight) > 0.5) {
        animate(group, { height: [`${oldHeight}px`, `${height}px`], marginBottom: [`${margin + height - oldHeight}px`, `${margin}px`], alignContent: ["start", "start"] });
    }

    for (const photo of photos) {
        const { box: from, fit } = before.pictures.get(photo);
        const { box: to } = after.pictures.get(photo);
        if (Math.abs(from.width - to.width) < 1 && Math.abs(from.height - to.height) < 1) {
            slide(photo, card);
            continue;
        }
        const image = picture(photo);
        const crop = image.closest(".crop");
        const { marginRight, marginBottom } = getComputedStyle(image);
        const [right, bottom] = [parseFloat(marginRight), parseFloat(marginBottom)];
        // Real sizes instead of a scale: the part of the photo that a small one leaves out appears without stretching.
        animate(image, {
            width: [`${from.width}px`, `${to.width}px`], height: [`${from.height}px`, `${to.height}px`],
            marginRight: [`${right + to.width - from.width}px`, `${right}px`], marginBottom: [`${bottom + to.height - from.height}px`, `${bottom}px`],
            translate: [`${from.left - to.left - card.x}px ${from.top - to.top - card.y}px`, "0px 0px"],
            maxWidth: ["none", "none"], maxHeight: ["none", "none"], minHeight: ["0px", "0px"],
            ...(crop && { objectFit: [fit, fit] }),
        });
        animate(photo, { zIndex: [1, 1] });
        for (const extra of extras) {
            if (extra.parentElement !== photo) continue;
            if (before.places.get(extra).width) slide(extra, card);
            else animate(extra, { opacity: [0, 1] });
        }
        if (!crop) continue;
        animate(crop, { overflow: ["visible", "visible"] });
        for (const added of [crop.querySelector(".area"), crop.nextElementSibling]) animate(added, { opacity: [0, 1] });
    }
}

// In Review and Compare: the photo itself becomes a drawing area, in the same place.
function setupDrawing(button) {
    const holder = button.closest("[data-drawable]");
    const thumb = holder.querySelector(".thumb");
    const group = button.closest("form.group");
    const result = group?.querySelector("[data-suggestions]") ?? document.getElementById("box-result");
    let area = JSON.parse(button.dataset.area || "null");
    // Only with photos you just added you see where the app found the bird.
    const showing = "found" in button.dataset;
    let found = JSON.parse(button.dataset.found || "null");
    let stage = null;
    let stand = null; // the photo in the list, while the real one is in the drawing area
    let height = 0; // where the photo was in the window before it opened
    let changed = false;

    const label = () => (button.textContent = stage ? tr("Done") : area ?? found ? tr("Adjust box") : tr("Draw a box"));
    const open = () => {
        const crop = document.createElement("div");
        // The same picture, not a new one: that would first be empty for a moment.
        const image = thumb.querySelector("img");
        const hint = document.createElement("p");
        const whole = document.createElement("button");
        stage = document.createElement("div");
        stage.className = "stage-crop";
        crop.className = "crop";
        stand = image.cloneNode();
        image.replaceWith(stand);
        image.alt = tr("Draw a box around the bird.");
        image.draggable = false;
        crop.append(image);
        hint.className = "muted";
        hint.textContent = `${tr("Draw a box around the bird. The suggestions update with it.")} `;
        Object.assign(whole, { type: "button", className: "link", textContent: tr("Use whole photo"), hidden: !area });
        hint.append(whole);
        stage.append(crop, hint);
        const picker = boxPicker(crop, area, async (next) => {
            area = next;
            changed = true;
            whole.hidden = !area;
            const others = group ? [...group.querySelectorAll('[name="photo"]:checked')].map((box) => box.value) : [];
            const seen = await recogniseBox(button.dataset.draw, area, result, others);
            if (!showing || !seen) return;
            found = seen;
            picker.found(found);
        }, found);
        whole.addEventListener("click", () => picker.clear());
        thumb.after(stage);
    };
    const close = () => {
        const image = stage.querySelector("img");
        image.alt = stand.alt;
        image.removeAttribute("draggable");
        stand.replaceWith(image);
        stage.remove();
        stage = null;
    };
    const toggle = () => {
        const { top, bottom } = (stage ?? holder).getBoundingClientRect();
        const inView = bottom > 0 && top < innerHeight;
        const opening = !stage;
        if (opening) {
            height = holder.getBoundingClientRect().top;
            open();
        } else {
            close();
        }
        thumb.hidden = opening;
        holder.classList.toggle("drawing", opening);
        label();
        if (opening) stage.scrollIntoView({ block: "nearest" });
        // Small again: back to where you were, otherwise the shorter page leaves you at the next series.
        else if (inView) scrollBy(0, holder.getBoundingClientRect().top - height);
    };
    button.addEventListener("click", () => {
        // The Compare page also shows suggestions elsewhere; those must change too.
        if (stage && !group && changed) return location.reload();
        smoothly(group, toggle);
    });
    label();
}

document.querySelectorAll("[data-draw]").forEach(setupDrawing);

// The page where you point out the bird in an added photo.
const page = document.getElementById("crop");
if (page) {
    const whole = document.getElementById("whole");
    const result = document.getElementById("result");
    const start = JSON.parse(page.dataset.area || "null");
    const hint = document.getElementById("box-hint");
    const look = async (area) => {
        whole.hidden = !area;
        const found = await recogniseBox(page.dataset.url, area, result);
        if (found) picker.found(found);
        hint.textContent = found ? tr("The app found the bird here. Adjust the box if it is wrong.") : tr("Draw a box around the bird.");
    };
    const picker = boxPicker(page, start, look);
    whole.addEventListener("click", () => picker.clear());
    look(start);
}

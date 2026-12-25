// Drawing a box around the bird. The box is in fractions of the photo (0 to 1).
const SMALLEST = 0.02;
const clamp = (value, low, high) => Math.min(Math.max(value, low), high);

/** Lets you draw a box on `crop` (an element exactly around the photo). `onChange` receives the box. */
function boxPicker(crop, area, onChange) {
    const frame = document.createElement("div");
    frame.className = "area";
    frame.innerHTML = '<i class="nw"></i><i class="ne"></i><i class="sw"></i><i class="se"></i>';
    crop.append(frame);

    const draw = () => {
        frame.hidden = !area;
        if (!area) return;
        for (const [side, value] of [["left", area.x], ["top", area.y], ["width", area.w], ["height", area.h]]) {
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
        const before = area;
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
            if (area && (area.w < SMALLEST || area.h < SMALLEST)) area = before;
            draw();
            if (area !== before) onChange(area);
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
    };
}

const requests = new WeakMap();

/** Looks for the bird in the box and puts the suggestions in `result`. `others`: photos from the same series. */
async function recogniseBox(url, area, result, others = []) {
    const mine = (requests.get(result) ?? 0) + 1;
    requests.set(result, mine);
    result.classList.add("busy");
    const body = new URLSearchParams(area ?? {});
    for (const id of others) body.append("photo", id);
    let text;
    try {
        const response = await fetch(url, { method: "POST", body });
        text = await response.text();
        if (!response.ok) text = `<p class="message error">${response.status < 500 ? text : tr("Recognition failed.")}</p>`;
    } catch {
        text = `<p class="message error">${tr("The app has stopped. Start it again.")}</p>`;
    }
    // Another box drawn in the meantime? Then only the last one counts.
    if (mine !== requests.get(result)) return;
    result.innerHTML = text;
    showKeys(result);
    result.classList.remove("busy");
}

// In Review and Compare: the photo itself becomes a drawing area, in the same place.
function setupDrawing(button) {
    const holder = button.closest("[data-drawable]");
    const thumb = holder.querySelector(".thumb");
    const group = button.closest("form.group");
    const result = group?.querySelector("[data-suggestions]") ?? document.getElementById("box-result");
    let area = JSON.parse(button.dataset.area || "null");
    let stage = null;
    let changed = false;

    const label = () => (button.textContent = stage ? tr("Done") : area ? tr("Adjust box") : tr("Draw a box"));
    const open = () => {
        const crop = document.createElement("div");
        const image = document.createElement("img");
        const hint = document.createElement("p");
        const whole = document.createElement("button");
        stage = document.createElement("div");
        stage.className = "stage-crop";
        crop.className = "crop";
        image.src = thumb.querySelector("img").src;
        image.alt = tr("Draw a box around the bird.");
        image.draggable = false;
        crop.append(image);
        hint.className = "muted";
        hint.textContent = `${tr("Draw a box around the bird. The suggestions update with it.")} `;
        Object.assign(whole, { type: "button", className: "link", textContent: tr("Use whole photo"), hidden: !area });
        hint.append(whole);
        stage.append(crop, hint);
        const picker = boxPicker(crop, area, (next) => {
            area = next;
            changed = true;
            whole.hidden = !area;
            const others = group ? [...group.querySelectorAll('[name="photo"]:checked')].map((box) => box.value) : [];
            recogniseBox(button.dataset.draw, area, result, others);
        });
        whole.addEventListener("click", () => picker.clear());
        thumb.after(stage);
    };
    button.addEventListener("click", () => {
        if (stage) {
            // The Compare page also shows suggestions elsewhere; those must change too.
            if (!group && changed) return location.reload();
            stage.remove();
            stage = null;
        } else {
            open();
        }
        thumb.hidden = Boolean(stage);
        holder.classList.toggle("drawing", Boolean(stage));
        label();
        if (stage) stage.scrollIntoView({ block: "nearest" });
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
    const look = (area) => {
        whole.hidden = !area;
        recogniseBox(page.dataset.url, area, result);
    };
    const picker = boxPicker(page, start, look);
    whole.addEventListener("click", () => picker.clear());
    look(start);
}

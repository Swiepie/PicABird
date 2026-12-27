// Which part of the main photo you see in Species: drag the photo and zoom.
// What falls outside the card stays faintly visible around it.
const CARD = 4 / 3; // as in base.css and images.py
const CLOSEST = 8;

/** Asks which part of the photo on this card you want to see, and saves it. */
function askFrame(card) {
    const image = card.querySelector("img");
    const address = new URL(image.src).pathname;
    const photo = make("img", { alt: "", draggable: false });
    const part = make("div", { className: "part" }, photo);
    const around = make("div", { className: "around" }, part);
    const slider = make("input", { type: "range", step: "any" });
    const problem = make("p", { className: "message error", hidden: true });
    problem.setAttribute("role", "status");
    const whole = make("button", { type: "button", className: "link" }, tr("Fit whole photo"));
    const standard = make("button", { type: "button", className: "link" }, tr("Reset"));
    const cancel = make("button", { type: "button", className: "button plain" }, tr("Cancel"));
    const save = make("button", { className: "button" }, tr("Save"));
    const form = make("form", { noValidate: true }, make("h2", {}, tr("Adjust preview")),
        make("p", { className: "muted" }, tr("Drag the photo and zoom in or out. The photo itself does not change.")),
        around, make("label", { className: "zoom" }, tr("Zoom"), slider), problem,
        make("div", { className: "row" }, make("div", {}, whole, " ", standard), cancel, save));
    const dialog = make("dialog", { className: "ask framing" }, form);
    dialog.setAttribute("aria-label", tr("Adjust preview"));

    // At zoom 1 the photo just fills the card. `wide` and `high` are its size then, with that of the card as 1.
    let [wide, high] = [1, 1];
    let zoom = 1;
    let middle = { x: 0.5, y: 0.5 }; // the point of the photo in the middle of the card
    let chosen = card.dataset.frame !== ""; // otherwise it is the middle of the photo, as always
    const farthest = () => 1 / Math.max(wide, high); // the whole photo
    const seen = () => ({ w: Math.min(1, 1 / (wide * zoom)), h: Math.min(1, 1 / (high * zoom)) });

    const draw = () => {
        zoom = clamp(zoom, farthest(), CLOSEST);
        const { w, h } = seen();
        middle = { x: clamp(middle.x, w / 2, 1 - w / 2), y: clamp(middle.y, h / 2, 1 - h / 2) };
        const [across, down] = [wide * zoom, high * zoom];
        Object.assign(photo.style, {
            width: `${across * 100}%`, height: `${down * 100}%`,
            left: `${(0.5 - middle.x * across) * 100}%`, top: `${(0.5 - middle.y * down) * 100}%`,
        });
        slider.value = Math.log(zoom);
    };
    const move = (x, y) => {
        chosen = true;
        const box = part.getBoundingClientRect();
        middle = { x: middle.x - x / (box.width * wide * zoom), y: middle.y - y / (box.height * high * zoom) };
        draw();
    };
    /** `at`: what is under the mouse stays there; otherwise the middle does. */
    const zoomTo = (wanted, at) => {
        const next = clamp(wanted, farthest(), CLOSEST);
        const box = part.getBoundingClientRect();
        const x = at ? (at.clientX - box.left) / box.width - 0.5 : 0;
        const y = at ? (at.clientY - box.top) / box.height - 0.5 : 0;
        middle = { x: middle.x + (x / wide) * (1 / zoom - 1 / next), y: middle.y + (y / high) * (1 / zoom - 1 / next) };
        zoom = next;
        chosen = true;
        draw();
    };

    photo.addEventListener("load", () => {
        const shape = photo.naturalWidth / photo.naturalHeight;
        [wide, high] = [Math.max(1, shape / CARD), Math.max(1, CARD / shape)];
        [slider.min, slider.max] = [Math.log(farthest()), Math.log(CLOSEST)];
        if (chosen) {
            const [x, y, w, h] = card.dataset.frame.split(",").map(Number);
            zoom = w < 1 ? 1 / w / wide : h < 1 ? 1 / h / high : farthest();
            middle = { x: x + w / 2, y: y + h / 2 };
        }
        draw();
        // The small image is there at once. Zoomed in you want a sharper one.
        const sharp = make("img", { src: `${address}?${address.startsWith("/online/") ? "large" : "medium"}=1` });
        sharp.decode().then(() => (photo.src = sharp.src)).catch(() => {});
    }, { once: true });
    photo.src = address;

    around.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        event.preventDefault();
        around.setPointerCapture(event.pointerId);
    });
    around.addEventListener("pointermove", (event) => {
        if (around.hasPointerCapture(event.pointerId)) move(event.movementX, event.movementY);
    });
    around.addEventListener("wheel", (event) => {
        event.preventDefault();
        // A mouse wheel sometimes counts in lines instead of pixels.
        const step = event.deltaY * (event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 20 : 1);
        zoomTo(zoom * Math.exp(-clamp(step, -25, 25) / (event.ctrlKey ? 100 : 250)), event);
    }, { passive: false });
    // Pinching on a Mac.
    let before = 1;
    around.addEventListener("gesturestart", (event) => {
        event.preventDefault();
        before = zoom;
    });
    around.addEventListener("gesturechange", (event) => {
        event.preventDefault();
        zoomTo(before * event.scale, event);
    });
    slider.addEventListener("input", () => zoomTo(Math.exp(slider.value)));
    whole.addEventListener("click", () => zoomTo(farthest()));
    standard.addEventListener("click", () => {
        [zoom, middle] = [1, { x: 0.5, y: 0.5 }];
        draw();
        chosen = false;
    });

    const STEPS = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
    dialog.addEventListener("keydown", (event) => {
        // The page behind it must not react too.
        event.stopPropagation();
        closeOnEscape(event, dialog);
        // After a click no button has the focus.
        if (event.key === "Enter" && !event.target.matches("button")) {
            event.preventDefault();
            form.requestSubmit(save);
            return;
        }
        const step = STEPS[event.key];
        if (event.target === slider || event.ctrlKey || event.metaKey || event.altKey) return;
        if (step) move(step[0] * 20, step[1] * 20);
        else if (event.key === "+" || event.key === "=") zoomTo(zoom * 1.1);
        else if (event.key === "-") zoomTo(zoom / 1.1);
        else return;
        event.preventDefault();
    });

    cancel.addEventListener("click", () => dialog.close());
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (save.disabled) return;
        save.disabled = true;
        const body = new URLSearchParams({ photo: card.dataset.photo });
        const { w, h } = seen();
        if (chosen) body.set("frame", [middle.x - w / 2, middle.y - h / 2, w, h].map((value) => Math.max(0, value).toFixed(4)).join());
        try {
            const response = await fetch(card.dataset.frameUrl, { method: "POST", body });
            if (!response.ok) throw new Error(response.status);
            const { src, frame } = await response.json();
            card.dataset.frame = frame;
            image.src = src;
            dialog.close();
        } catch {
            problem.textContent = tr("Saving failed. Restart the app.");
            problem.hidden = false;
            save.disabled = false;
        }
    });
    dialog.addEventListener("close", () => {
        dialog.remove();
        card.focus({ preventScroll: true });
    });
    document.body.append(dialog);
    dialog.showModal();
    save.focus();
}

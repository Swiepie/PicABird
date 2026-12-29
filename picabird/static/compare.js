// Two photos side by side. They zoom and move together, so you see which is sharper.
document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-compare]");
    if (!button) return;
    const group = button.closest(".tidy");
    const boxes = group ? selectBoxes(group) : chosenBoxes();
    if (boxes.length > 1) openCompare(boxes, group, button);
});

/** `group`: in Clean up the form of the group, otherwise you compare what you chose yourself. */
function openCompare(boxes, group, button) {
    const title = group?.querySelector("h2").firstChild.textContent.trim(); // already at the top
    const items = boxes.map((box) => {
        const item = box.closest("li");
        const thumb = item.querySelector(".thumb");
        const small = item.querySelector("img")?.src;
        const large = thumb?.dataset.large ?? (box.name === "online" ? `/online/${box.value}?large=1` : `/image/${box.value}?large=1`);
        const about = (thumb?.dataset.caption ?? item.querySelector("img")?.alt ?? "").split(" · ").filter((part) => part !== title).join(" · ");
        return { box, small, large, about, item };
    });
    // With two photos of your own you choose right away which to keep.
    const direct = items.length === 2 && boxes.every((box) => box.name === "photo") && (group || together.dataset.keepUrl);
    const panes = [];
    let zoom = 1;
    let locked = true;

    const symbol = (name, label, action, className = "") => {
        const element = make("button", { type: "button", className, title: label, onclick: action });
        element.innerHTML = drawing(DRAWINGS[name]);
        element.setAttribute("aria-label", label);
        return element;
    };

    const makePane = (start) => {
        const failed = make("p", { hidden: true }, tr("This photo could not be loaded."));
        const stage = make("div", { className: "stage" }, make("img"), failed);
        const about = make("span", { className: "about" });
        const keep = make("button", { type: "button", className: "wide" });
        const pane = { index: start, x: 0.5, y: 0.5, image: stage.firstChild, stage };
        const other = () => panes.find((each) => each !== pane);
        /** The photo as it would fit in the frame. */
        pane.fitted = () => {
            const ratio = pane.image.naturalWidth / pane.image.naturalHeight || 1.5;
            const width = Math.min(stage.clientWidth, stage.clientHeight * ratio);
            return { width, height: width / ratio };
        };
        pane.draw = () => {
            const { width, height } = pane.fitted();
            // Not past the edge of the photo.
            const inside = (value, size, room) => {
                const edge = Math.min(0.5, room / size / 2);
                return Math.min(1 - edge, Math.max(edge, value));
            };
            pane.x = inside(pane.x, width * zoom, stage.clientWidth);
            pane.y = inside(pane.y, height * zoom, stage.clientHeight);
            Object.assign(pane.image.style, {
                width: `${width * zoom}px`, height: `${height * zoom}px`,
                left: `${stage.clientWidth / 2 - pane.x * width * zoom}px`, top: `${stage.clientHeight / 2 - pane.y * height * zoom}px`,
            });
            stage.classList.toggle("zoomed", zoom > 1);
        };
        const shower = photoShower((ready) => {
            const image = ready ?? make("img");
            image.hidden = false;
            pane.image.replaceWith(image);
            pane.image = image;
            pane.draw();
        }, () => {
            pane.image.hidden = true;
            failed.hidden = false;
        });
        pane.show = (index) => {
            pane.index = index;
            const { small, large, about: text, item } = items[index];
            pane.image.hidden = false;
            failed.hidden = true;
            shower.show({ small, large }, items.length > 2 ? [items[pane.after(1)]] : []);
            stage.dataset.reveal = item.querySelector(".thumb")?.dataset.reveal ?? "";
            stage.dataset.revealLabel = item.querySelector(".thumb")?.dataset.revealLabel ?? "";
            const marks = [item.querySelector('.heart[aria-pressed="true"]') && tr("heart"), item.querySelector('.thumb[data-good="1"]') && tr("good photo"),
                item.querySelector("[data-sharpest]:not([hidden])") && tr("sharpest")];
            about.textContent = [text, ...marks, items.length > 2 && tr("{number} of {total}", { number: index + 1, total: items.length })].filter(Boolean).join(" · ");
            pane.mark();
        };
        pane.stop = shower.stop;
        pane.mark = () => {
            keep.textContent = direct ? tr("Keep this one") : group ? tr("Keep") : tr("Select");
            if (!direct) keep.setAttribute("aria-pressed", String(items[pane.index].box.checked));
        };
        /** The next photo that is not in the other frame yet. */
        pane.after = (by) => {
            let index = pane.index;
            do index = (index + by + items.length) % items.length;
            while (index === other().index);
            return index;
        };
        pane.step = (by) => pane.show(pane.after(by));
        keep.addEventListener("click", () => {
            const { box } = items[pane.index];
            if (direct) return keepOnly(box);
            box.checked = !box.checked;
            box.closest(".tidy")?.setAttribute("data-touched", "");
            chosenChanged();
            for (const each of panes) each.mark();
        });

        // Dragging, with the mouse or with two fingers.
        let grip = null;
        let dragged = false;
        stage.addEventListener("pointerdown", (event) => {
            dragged = false;
            if (zoom === 1 || event.button !== 0) return;
            grip = { x: event.clientX, y: event.clientY };
            stage.setPointerCapture(event.pointerId);
        });
        stage.addEventListener("pointermove", ({ clientX, clientY }) => {
            if (!grip || (!dragged && Math.hypot(clientX - grip.x, clientY - grip.y) < 4)) return;
            dragged = true;
            stage.classList.add("dragging");
            move(pane, grip.x - clientX, grip.y - clientY);
            grip = { x: clientX, y: clientY };
        });
        stage.addEventListener("lostpointercapture", () => {
            grip = null;
            stage.classList.remove("dragging");
        });
        stage.addEventListener("click", (event) => dragged || zoomTo(pane, zoom > 1 ? 1 : actual(pane), event));
        stage.addEventListener("wheel", (event) => {
            event.preventDefault();
            const step = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 20 : 1;
            if (event.ctrlKey) zoomTo(pane, zoom * Math.exp(-Math.max(-25, Math.min(25, event.deltaY)) / 100), event);
            else move(pane, event.deltaX * step, event.deltaY * step);
        }, { passive: false });
        let before = 1;
        stage.addEventListener("gesturestart", (event) => {
            event.preventDefault();
            before = zoom;
        });
        stage.addEventListener("gesturechange", (event) => {
            event.preventDefault();
            zoomTo(pane, before * event.scale, event);
        });
        const buttons = items.length > 2
            ? [symbol("left", tr("Previous photo"), () => pane.step(-1)), symbol("right", tr("Next photo"), () => pane.step(1))] : [];
        pane.element = make("section", {}, stage, make("footer", {}, ...buttons, about, keep));
        return pane;
    };

    /** Actual size, and at least double. */
    const actual = (pane) => Math.max(2, pane.image.naturalWidth / pane.fitted().width / devicePixelRatio || 2);
    const follow = (pane) => (locked ? panes : [pane]);
    const move = (from, x, y) => {
        for (const pane of follow(from)) {
            const { width, height } = pane.fitted();
            pane.x += x / width / zoom;
            pane.y += y / height / zoom;
            pane.draw();
        }
    };
    // What is under the mouse stays there, in both frames at the same place.
    const zoomTo = (from, wanted, { clientX, clientY }) => {
        const box = from.stage.getBoundingClientRect();
        const [x, y] = [clientX - box.left - box.width / 2, clientY - box.top - box.height / 2];
        const next = Math.min(Math.max(1, wanted), Math.max(8, 2 * actual(from)));
        for (const pane of panes) {
            const { width, height } = pane.fitted();
            pane.x += (x / width) * (1 / zoom - 1 / next);
            pane.y += (y / height) * (1 / zoom - 1 / next);
        }
        zoom = next;
        for (const pane of panes) pane.draw();
    };

    const keepOnly = (box) => {
        const form = make("form", { method: "post", action: group ? group.action : together.dataset.keepUrl, hidden: true });
        const field = (name, value) => form.append(make("input", { type: "hidden", name, value }));
        for (const each of boxes) field("all", each.value);
        field("photo", box.value);
        field("kind", group?.querySelector('[name="kind"]').value ?? "");
        document.body.append(form);
        sessionStorage.setItem("back", "1");
        sent = true;
        form.submit();
    };

    const lock = make("button", { type: "button", className: "wide", title: tr("Zoom and move") }, tr("Move together"));
    const showLock = () => lock.setAttribute("aria-pressed", String(locked));
    lock.addEventListener("click", () => {
        locked = !locked;
        showLock();
    });
    const top = make("header", {}, symbol("left", tr("Back"), () => dialog.close(), "back"),
        make("div", { className: "title" }, make("strong", {}, tr("Compare"))), make("div", { className: "actions" }, lock));
    if (title) top.querySelector("strong").textContent = title;
    // If one is already on "keep", you start with that.
    const first = Math.max(0, group ? boxes.findIndex((box) => box.checked) : 0);
    panes.push(makePane(first), makePane(first === 0 ? 1 : 0));
    const dialog = make("dialog", { className: "viewer versus-view" }, make("div", { className: "frame" }, top,
        make("div", { className: "panes" }, ...panes.map((pane) => pane.element))));
    dialog.setAttribute("aria-label", tr("Compare"));
    dialog.addEventListener("keydown", (event) => {
        claim(event);
        if (["ArrowLeft", "ArrowRight"].includes(event.key)) event.preventDefault(); // otherwise a Mac beeps
        if (items.length > 2 && event.key === "ArrowLeft") panes[1].step(-1);
        if (items.length > 2 && event.key === "ArrowRight") panes[1].step(1);
        if (!event.repeat && pressed(event) === shortcuts.back && event.key !== "Escape") dialog.close();
        closeOnEscape(event, dialog);
        event.stopPropagation();
    });
    const resized = new ResizeObserver(() => panes.forEach((pane) => pane.draw()));
    dialog.addEventListener("close", () => {
        dialog.remove();
        for (const pane of panes) pane.stop();
        resized.disconnect();
        button.focus();
    });
    document.body.append(dialog);
    dialog.showModal();
    dialog.focus();
    showLock();
    for (const pane of panes) {
        resized.observe(pane.stage);
        pane.show(pane.index);
    }
}

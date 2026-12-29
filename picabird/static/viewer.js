// A click on a photo shows it large, above the page. Browsing goes through the
// photos of the same list ([data-gallery]); another click or pinching zooms in.
document.addEventListener("click", (event) => {
    const thumb = event.target.closest?.("[data-large]");
    if (thumb) openThumb(thumb);
});

function openThumb(thumb) {
    const gallery = thumb.closest("[data-gallery]") ?? document.body;
    const all = [...gallery.querySelectorAll("[data-large]")].filter((item) => !item.closest("[hidden]"));
    const decideUrl = gallery.dataset.decideUrl;
    const items = all.map((item) => ({ ...item.dataset, box: decideUrl ? null : boxOf(item), photo: item.closest("li")?.querySelector(".select")?.value, small: item.querySelector("img")?.src, ...heartOf(item), ...mainOf(item) }));
    openViewer(items, all.indexOf(thumb), (index) => all[index].focus(), decideUrl, "decideRaws" in gallery.dataset);
}

// A trip: the photos large one by one, each time good or bad. In an album: whether the RAW file stays.
document.querySelector("[data-one-by-one]")?.addEventListener("click", () => openThumb(document.querySelector("[data-decide-url] .thumb")));

/** The heart next to a small photo. */
function heartOf(thumb) {
    const button = thumb.parentElement.querySelector(":scope > .heart");
    return button ? { heart: button.dataset.heart, hearted: button.getAttribute("aria-pressed") === "true" } : {};
}

/** The button for the main photo, on the page of a species. */
function mainOf(thumb) {
    const button = thumb.parentElement.querySelector(":scope > [data-main]");
    return button ? { main: button.dataset.main, isMain: button.getAttribute("aria-pressed") === "true" } : {};
}

/** The tick of a photo, on a page where you choose photos. */
const boxOf = (thumb) => (choosing() || thumb.closest("[data-flip]") ? thumb.closest("li")?.querySelector(".select") : null);

/** Adds a photo to the good photos or takes it out. */
async function setGood(key, on) {
    const tell = (value) => document.dispatchEvent(new CustomEvent("good", { detail: { key, on: value } }));
    tell(on);
    try {
        const response = await fetch(document.body.dataset.goodUrl + key.slice(1), { method: "POST", body: new URLSearchParams({ on: on ? "1" : "0" }) });
        if (!response.ok) throw new Error(response.status);
    } catch {
        tell(!on);
    }
}

function make(tag, properties = {}, ...children) {
    const element = Object.assign(document.createElement(tag), properties);
    element.append(...children);
    return element;
}

const drawing = (path, size = 20) =>
    `<svg viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`;
const DRAWINGS = {
    left: "M14.5 5 8 12l6.5 7",
    right: "M9.5 5 16 12l-6.5 7",
    info: "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM12 11.5v4.5M12 8v.01",
    expand: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
    shrink: "M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5",
    star: "m12 3.5 2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z",
    heart: "M12 20.5 4.2 12.7a5 5 0 0 1 7.1-7.1l.7.7.7-.7a5 5 0 0 1 7.1 7.1z",
};

/** Choosing good or bad per photo of a trip. Every choice moves the photo at once; you carry on in the meantime.
 *  `raws`: in an album, where only the RAW file of the photo moves. */
function setupDecide(url, raws, items, show, current) {
    const made = []; // what was moved, for undo
    let queue = Promise.resolve();
    let changed = false;
    const problem = make("p", { className: "message error", hidden: true });
    problem.setAttribute("role", "status");
    const send = async (path, body) => {
        const answer = await fetch(path, { method: "POST", body, headers: { Accept: "application/json" } })
            .then((response) => (response.ok ? response.json() : Promise.reject()))
            .catch(() => ({ problem: tr("That failed. Try again.") }));
        problem.textContent = answer.problem;
        problem.hidden = !answer.problem;
        return answer.problem ? null : answer;
    };
    const choose = (to) => {
        const index = current();
        if (index === null) return;
        const item = items[index];
        const before = item.choice;
        if (before !== to) {
            item.choice = to;
            changed = true;
            queue = queue.then(async () => {
                const answer = await send(url, new URLSearchParams({ photo: item.photo, to }));
                // A RAW file that stays has not moved, so there is nothing to put back either.
                if (answer) made.push({ index, before, moved: answer.moved ?? true });
                else {
                    item.choice = before;
                    show(index);
                }
            });
        }
        // The next one still to do; at the end what you skipped along the way.
        const left = (_, i) => i !== index && !items[i].choice;
        const next = items.findIndex((item, i) => i > index && left(item, i));
        show(next >= 0 ? next : items.findIndex(left));
    };
    const undo = () => {
        queue = queue.then(async () => {
            const last = made.at(-1);
            if (!last || (last.moved && !(await send(`${url}/back`)))) return;
            made.pop();
            items[last.index].choice = last.before;
            show(last.index);
        });
    };
    const option = (to, label) => {
        const element = make("button", { type: "button", className: "wide", onclick: () => choose(to) }, label, make("kbd", {}, keyLabel(shortcuts[to])));
        element.dataset.to = to;
        return element;
    };
    const back = make("button", { type: "button", className: "wide", title: keyLabel(shortcuts.undo), onclick: undo }, tr("Undo"));
    const bar = make("div", { className: "verdict" }, option("drop", raws ? tr("Remove RAW file") : tr("Bad")),
        option("keep", raws ? tr("Keep RAW file") : tr("Good")), back);
    return {
        bar, problem, choose, undo,
        mark: () => {
            const index = current();
            for (const element of bar.querySelectorAll("[data-to]")) {
                element.disabled = index === null;
                element.setAttribute("aria-pressed", String(index !== null && items[index].choice === element.dataset.to));
            }
            back.classList.toggle("gone", !items.some((item) => item.choice));
        },
        summary: () => {
            const good = items.filter((item) => item.choice === "keep").length;
            const bad = items.filter((item) => item.choice === "drop").length;
            return raws ? tr("RAW files: {good} kept, {bad} removed", { good, bad }) : tr("{good} good, {bad} bad", { good, bad });
        },
        /** Everything chosen, and something kept? Then the page behind it asks whether you are done, see finish.js. */
        whenDone: async (close) => {
            await queue;
            if (current() === null && !raws && items.some((item) => item.choice === "keep")) close();
        },
        /** Only when everything has moved is the page behind it right again. */
        close: async () => {
            if (!changed) return false;
            await queue;
            sessionStorage.setItem("back", "1");
            location.reload();
            return true;
        },
    };
}

/** Shows one photo after another without a photo ever appearing at the size of the previous one: `place(image)` only
 *  gets images that are loaded and decoded, first the small one if the large one takes a while. `place(null)` when even
 *  that takes long, `fail()` when the photo does not load. */
function photoShower(place, fail) {
    const kept = new Map(); // address → { image, loaded }, only for this photo and its neighbours
    let turn = 0;
    let placed = null;
    const get = (url) => {
        if (!kept.has(url)) {
            // "sync": the browser may not show an empty frame first while it is still decoding.
            const image = make("img", { draggable: false, decoding: "sync", alt: "" });
            const loaded = new Promise((resolve, reject) => {
                image.addEventListener("load", resolve, { once: true });
                image.addEventListener("error", reject, { once: true });
            });
            loaded.catch(() => kept.get(url)?.image === image && kept.delete(url)); // next time try again
            kept.set(url, { image, loaded });
            image.src = url;
        }
        return kept.get(url);
    };
    const decoded = async ({ image, loaded }) => {
        await loaded;
        await image.decode().catch(() => {}); // it did load, so it can be shown
    };
    const put = (image) => {
        placed = image;
        place(image);
    };
    return {
        /** `near`: the photos you will probably see next, as { small, large }. They load after this one. */
        show({ small, large }, near = []) {
            const mine = ++turn;
            const wanted = new Set([small, large, ...near.flatMap((item) => [item.small, item.large])]);
            for (const [url, { image }] of kept) {
                if (wanted.has(url)) continue;
                kept.delete(url);
                // Do not keep loading what you have already passed.
                if (image !== placed && !image.complete) image.removeAttribute("src");
            }
            for (const item of near) if (item.small) get(item.small);
            const big = get(large);
            if (placed === big.image) put(placed);
            let shown = placed === big.image; // something of this photo is there
            let done = false;
            const current = () => mine === turn && !done;
            if (small && !shown) {
                const little = get(small);
                // A large photo that is ready only needs a moment; then the small one would just be a flash.
                const wait = big.image.complete ? 80 : 0;
                Promise.all([decoded(little), new Promise((resolve) => setTimeout(resolve, wait))]).then(() => {
                    if (!current()) return;
                    shown = true;
                    put(little.image);
                }, () => {});
            }
            // The previous photo may not stay below the name of this one.
            setTimeout(() => current() && !shown && put(null), 200);
            decoded(big).then(() => {
                if (!current()) return;
                done = true;
                if (placed !== big.image) put(big.image);
            }, () => {
                if (!current()) return;
                done = true;
                fail();
            }).then(() => {
                if (mine === turn) for (const item of near) decoded(get(item.large)).catch(() => {});
            });
        },
        /** Nothing that is still loading may appear any more. */
        stop() {
            turn++;
        },
    };
}

/** items: { small, large, caption, page, pageLabel, heart, hearted, good, main, isMain }; good is "1", "0" or nothing. Also used by frontend/ts/components/photo.ts. */
function openViewer(items, start, onClose, decideUrl, raws = false) {
    let index = start;
    let ended = false; // every photo of the trip has a choice
    const button = (className, label, icon, action) => {
        const element = make("button", { type: "button", className, title: label, onclick: action });
        element.innerHTML = drawing(DRAWINGS[icon]);
        element.setAttribute("aria-label", label);
        return element;
    };

    // The image in it changes, so the mouse and the size belong to `photo`.
    let image = make("img");
    const photo = make("div", { className: "photo" }, image);
    const failed = make("p", { hidden: true }, tr("This photo could not be loaded."));
    const stage = make("div", { className: "stage" }, photo, failed);
    let fresh = true; // of the photo you chose there is nothing yet
    const shower = photoShower((ready) => {
        image = ready ?? make("img");
        if (ready) image.alt = items[index].caption;
        if (fresh) zoom = 1;
        fresh = !ready;
        photo.replaceChildren(image);
        layout();
    }, () => {
        photo.hidden = true;
        failed.hidden = false;
    });
    const name = make("strong");
    const about = make("span");
    const link = make("a", { className: "wide" });
    const strip = make("div", { className: "film" });
    const panel = make("aside", { hidden: true });

    const showGood = () => {
        const { good } = items[index];
        star.hidden = good === undefined;
        star.setAttribute("aria-pressed", String(good === "1"));
        showMainPhoto();
    };
    const show = (next) => {
        ended = next < 0 && Boolean(decide);
        if (ended) return showEnd();
        index = (next + items.length) % items.length;
        const { small, large, caption, page, pageLabel, heart: key, hearted, bird } = items[index];
        another.hidden = !key?.startsWith("p");
        heart.hidden = info.hidden = !key;
        heart.dataset.heart = key ?? "";
        heart.setAttribute("aria-pressed", String(Boolean(hearted)));
        showGood();
        showChosen();
        stage.dataset.reveal = items[index].reveal ?? "";
        stage.dataset.revealLabel = items[index].revealLabel ?? "";
        failed.hidden = true;
        failed.textContent = tr("This photo could not be loaded.");
        photo.hidden = false;
        fresh = true;
        // The next ones are then ready.
        const near = (decide ? [1, 2] : [1, -1]).map((by) => items[(index + by + items.length) % items.length]);
        shower.show({ small, large }, near);
        const [first, ...rest] = named(caption, bird).split(" · ");
        name.textContent = first;
        about.textContent = [...rest, items.length > 1 ? tr("{number} of {total}", { number: index + 1, total: items.length }) : ""].filter(Boolean).join(" · ");
        link.hidden = !page;
        link.href = page ?? "";
        link.textContent = pageLabel ?? tr("Compare");
        const outside = page?.startsWith("https:");
        link.target = outside ? "_blank" : "";
        link.rel = outside ? "noopener noreferrer" : "";
        showStrip();
        void showInfo();
        decide?.mark();
    };
    const showEnd = () => {
        shower.stop();
        photo.hidden = true;
        failed.hidden = false;
        failed.textContent = decide.summary();
        stage.dataset.reveal = "";
        name.textContent = tr("Done");
        about.textContent = "";
        showStrip();
        decide.mark();
        void decide.whenDone(() => dialog.close());
    };
    /** Previous or next. At the end you first go back to the last photo. */
    const step = (by) => show(ended ? index : (index + by + items.length) % items.length);
    const decide = decideUrl && setupDecide(decideUrl, raws, items, show, () => (ended ? null : index));

    /** The photos before and after, with this one in the middle. */
    const showStrip = () => {
        strip.hidden = items.length < 2;
        const from = Math.max(0, index - 15);
        strip.replaceChildren(...items.slice(from, index + 16).map(({ small, caption, choice }, i) => {
            const picture = make("button", { type: "button", tabIndex: -1, onclick: () => show(from + i) });
            picture.setAttribute("aria-label", caption);
            if (choice) picture.dataset.choice = choice;
            if (from + i === index && !ended) picture.setAttribute("aria-current", "true");
            if (small) picture.append(make("img", { src: small, alt: "", onerror: (event) => event.target.remove() }));
            return picture;
        }));
        strip.style.setProperty("--before", index - from);
    };

    // The panel with details stays on or off until you change it.
    const infoOn = () => localStorage.getItem("viewer-info") === "on";
    const showInfo = async () => {
        const key = items[index].heart;
        const on = Boolean(key) && infoOn();
        panel.hidden = !on;
        info.setAttribute("aria-pressed", String(on));
        if (!on || panel.dataset.key === key) return;
        panel.dataset.key = key;
        const text = await fetch(`${document.body.dataset.infoUrl}${key}/details`)
            .then((response) => (response.ok ? response.text() : Promise.reject()))
            .catch(() => `<p class="muted">${tr("The details could not be loaded.")}</p>`);
        // Browsed on in the meantime? Then the answer comes too late.
        if (panel.dataset.key !== key) return;
        panel.innerHTML = text;
        panel.scrollTop = 0;
    };
    const toggleInfo = () => {
        localStorage.setItem("viewer-info", infoOn() ? "off" : "on");
        void showInfo();
    };

    // Another place, chosen from the panel.
    const placed = () => {
        panel.dataset.key = "";
        void showInfo();
    };
    document.addEventListener("placed", placed);

    const heart = button("heart", tr("Heart"), "heart", () => {});
    // Also remember the heart of another photo, for when you browse back.
    const remember = ({ detail }) => {
        for (const item of items) if (item.heart === detail.key) item.hearted = detail.on;
    };
    document.addEventListener("heart", remember);

    // Only for photos on your computer with a bird.
    const toggleGood = () => void setGood(items[index].heart, items[index].good !== "1");
    const star = button("star", tr("Good photo"), "star", toggleGood);
    let sorted = false;
    const rememberGood = ({ detail }) => {
        for (const item of items) if (item.heart === detail.key) item.good = detail.on ? "1" : "0";
        sorted = true;
        showGood();
    };
    document.addEventListener("good", rememberGood);

    // On the page of a species. A photo that is not a good one yet first needs a star.
    const mainPhoto = make("button", { type: "button", className: "wide", title: tr("The photo you see in Species") }, tr("Main photo"));
    const showMainPhoto = () => {
        const { main, isMain, good } = items[index];
        mainPhoto.hidden = !main || good === "0";
        mainPhoto.setAttribute("aria-pressed", String(Boolean(isMain)));
    };
    mainPhoto.addEventListener("click", () => void setMain(items[index].main));
    const rememberMain = ({ detail }) => {
        for (const item of items) item.isMain = Boolean(item.main) && item.main === detail.key;
        showMainPhoto();
    };
    document.addEventListener("main", rememberMain);

    // Where you choose photos, you can do so here too.
    const pick = make("button", { type: "button", className: "wide", title: tr("Space bar") }, tr("Select"));
    const showChosen = () => {
        pick.hidden = !items[index].box;
        pick.setAttribute("aria-pressed", String(Boolean(items[index].box?.checked)));
    };
    const togglePick = () => {
        const { box } = items[index];
        box.checked = !box.checked;
        box.closest(".tidy")?.setAttribute("data-touched", "");
        showChosen();
        chosenChanged();
    };
    pick.addEventListener("click", togglePick);

    // Another bird, while you browse on. The page behind it follows when you close the photo.
    let moved = null;
    const another = make("button", { type: "button", className: "wide", title: keyLabel(shortcuts.species) }, tr("Another bird"));
    const named = (caption, bird) => {
        if (!bird) return caption;
        const parts = caption.split(" · ");
        // Without a bird, the caption starts with the date.
        return [bird, ...parts.slice(items[index].named || parts[0] === tr("No bird") ? 1 : 0)].join(" · ");
    };
    const askAnother = () => askBird({ key: items[index].heart }, (photo, bird) => {
        moved = photo;
        for (const item of items.filter((each) => each.heart === photo.key)) {
            item.named ??= item.good !== undefined;
            Object.assign(item, { bird, good: item.good ?? "0" });
        }
        panel.dataset.key = "";
        show(index);
    });
    another.addEventListener("click", askAnother);

    const info = button("", tr("Data"), "info", toggleInfo);
    const previous = button("previous", tr("Previous photo"), "left", () => step(-1));
    const next = button("next", tr("Next photo"), "right", () => step(1));
    previous.hidden = next.hidden = items.length < 2;

    // Full screen; where that is not possible, the photo fills the window.
    const isFull = () => frame.classList.contains("full");
    const setFull = (on) => {
        frame.classList.toggle("full", on);
        if (decide) {
            (on ? top.querySelector(".title") : strip).after(decide.bar);
            dialog.focus(); // a moved button loses focus, and then the keys no longer work
        }
        full.innerHTML = drawing(DRAWINGS[on ? "shrink" : "expand"]);
        full.title = on ? tr("Exit full screen") : tr("Full screen");
        full.setAttribute("aria-label", full.title);
        wake();
        layout();
    };
    const toggleFull = async () => {
        const on = !isFull();
        setFull(on);
        if (on) await frame.requestFullscreen?.().catch(() => {});
        else if (document.fullscreenElement === frame) await document.exitFullscreen();
    };
    const full = button("", tr("Full screen"), "expand", toggleFull);
    const left = () => {
        if (isFull() && document.fullscreenElement !== frame) setFull(false);
    };
    // In full screen the buttons disappear when you hold the mouse still.
    let sleep;
    const wake = () => {
        frame.classList.remove("idle");
        clearTimeout(sleep);
        sleep = setTimeout(() => frame.classList.toggle("idle", isFull() && !top.matches(":hover, :focus-within:has(:focus-visible)")), 2500);
    };

    // Zooming: 1 fits the window. What is under the mouse stays there.
    let zoom = 1;
    const fit = () => fitted() / image.naturalWidth;
    const layout = () => {
        stage.classList.toggle("zoomed", zoom > 1);
        if (image.naturalWidth) photo.style.width = `${fitted() * zoom}px`;
    };
    /** The width that just fits. Scrollbars do not count, otherwise the photo jumps. */
    const fitted = () => Math.min(stage.offsetWidth, (stage.offsetHeight * image.naturalWidth) / image.naturalHeight);
    const resized = new ResizeObserver(layout);
    resized.observe(stage);
    const zoomTo = (wanted, { clientX, clientY }) => {
        if (photo.hidden || !image.naturalWidth) return;
        const box = photo.getBoundingClientRect();
        const inside = (value) => Math.min(1, Math.max(0, value));
        const x = inside((clientX - box.left) / box.width);
        const y = inside((clientY - box.top) / box.height);
        zoom = Math.min(Math.max(1, wanted), Math.max(5, 2 / fit()));
        layout();
        const now = photo.getBoundingClientRect();
        stage.scrollBy(now.left + x * now.width - clientX, now.top + y * now.height - clientY);
    };
    // Zoomed in you move freely in every direction; a Mac keeps ordinary scrolling on one axis.
    let restX = 0;
    let restY = 0;
    const pan = (x, y) => {
        // A window scrolls by whole pixels: what is left over counts next time.
        restX += x;
        restY += y;
        stage.scrollBy(Math.trunc(restX), Math.trunc(restY));
        restX %= 1;
        restY %= 1;
    };
    let grip = null;
    let dragged = false;
    photo.addEventListener("pointerdown", (event) => {
        dragged = false;
        if (zoom === 1 || event.pointerType !== "mouse" || event.button !== 0) return;
        grip = { x: event.clientX, y: event.clientY };
        photo.setPointerCapture(event.pointerId);
    });
    photo.addEventListener("pointermove", ({ clientX, clientY }) => {
        if (!grip) return;
        // A click where the mouse trembles a little stays a click.
        if (!dragged && Math.hypot(clientX - grip.x, clientY - grip.y) < 4) return;
        dragged = true;
        stage.classList.add("dragging");
        pan(grip.x - clientX, grip.y - clientY);
        grip = { x: clientX, y: clientY };
    });
    photo.addEventListener("lostpointercapture", () => {
        grip = null;
        stage.classList.remove("dragging");
    });
    // A click switches between fitting and actual size, and at least double.
    photo.addEventListener("click", (event) => dragged || zoomTo(zoom > 1 ? 1 : Math.max(2, 1 / fit()), event));
    // Pinching on a trackpad: Windows sends that as scrolling with Ctrl, a Mac as a gesture.
    stage.addEventListener("wheel", (event) => {
        if (!event.ctrlKey && zoom === 1) return;
        event.preventDefault();
        if (!event.ctrlKey) {
            // A mouse wheel sometimes counts in lines instead of pixels.
            const step = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 20 : 1;
            pan(event.deltaX * step, event.deltaY * step);
            return;
        }
        zoomTo(zoom * Math.exp(-Math.max(-25, Math.min(25, event.deltaY)) / 100), event);
    }, { passive: false });
    let before = 1;
    stage.addEventListener("gesturestart", (event) => {
        event.preventDefault();
        before = zoom;
    });
    stage.addEventListener("gesturechange", (event) => {
        event.preventDefault();
        zoomTo(before * event.scale, event);
    });

    const top = make("header", {},
        button("back", tr("Back"), "left", () => dialog.close()),
        previous, make("div", { className: "title" }, name, about),
        make("div", { className: "actions" }, pick, mainPhoto, star, heart, info, full, another, link), next);
    const frame = make("div", { className: "frame" }, top, stage, strip, panel);
    if (decide) {
        strip.after(decide.bar);
        stage.before(decide.problem);
    }
    frame.addEventListener("pointermove", wake);
    document.addEventListener("fullscreenchange", left);
    const dialog = make("dialog", { className: "viewer" }, frame);
    dialog.setAttribute("aria-label", tr("Photo"));
    dialog.addEventListener("keydown", (event) => {
        const key = pressed(event);
        claim(event);
        if (["ArrowLeft", "ArrowRight"].includes(event.key)) event.preventDefault(); // otherwise a Mac beeps
        if (items.length > 1 && event.key === "ArrowLeft") step(-1);
        if (items.length > 1 && event.key === "ArrowRight") step(1);
        if (decide && ["keep", "drop", "undo"].some((action) => key === shortcuts[action])) {
            event.preventDefault();
            if (event.repeat) return event.stopPropagation();
            if (key === shortcuts.undo) decide.undo();
            else decide.choose(key === shortcuts.keep ? "keep" : "drop");
        }
        if (!pick.hidden && event.key === " ") {
            event.preventDefault(); // otherwise the space bar also presses the button you are on
            if (!event.repeat) togglePick();
        }
        if (!event.repeat && !heart.hidden && key === shortcuts.heart) toggleHeart(heart);
        if (!event.repeat && !star.hidden && key === shortcuts.good) toggleGood();
        if (!event.repeat && !info.hidden && key === shortcuts.info) toggleInfo();
        if (!event.repeat && key === shortcuts.full) void toggleFull();
        if (!event.repeat && !another.hidden && key === shortcuts.species) {
            event.preventDefault(); // otherwise the letter ends up in the field
            askAnother();
        }
        if (!event.repeat && key === shortcuts.back && key !== "Escape") dialog.close();
        if (event.key === "Escape" && isFull()) {
            event.preventDefault();
            if (!event.repeat) void toggleFull();
        }
        closeOnEscape(event, dialog);
        // The map behind it must not react too.
        event.stopPropagation();
    });
    dialog.addEventListener("click", (event) => {
        if (event.target === stage && !isFull()) dialog.close();
    });
    dialog.addEventListener("close", async () => {
        dialog.remove();
        shower.stop();
        resized.disconnect();
        clearTimeout(sleep);
        document.removeEventListener("heart", remember);
        document.removeEventListener("good", rememberGood);
        document.removeEventListener("main", rememberMain);
        document.removeEventListener("placed", placed);
        document.removeEventListener("fullscreenchange", left);
        if (moved) return birdChosen(moved);
        // The page of a species shows the good photos separately.
        if (await decide?.close()) return;
        if (sorted && document.querySelector("[data-sorted-by-good]")) {
            sessionStorage.setItem("back", "1");
            location.reload();
        } else onClose?.(index);
    });
    // If the map is full screen, the photo must be inside it.
    (document.fullscreenElement ?? document.body).append(dialog);
    dialog.showModal();
    // Not a border around the first button right away.
    dialog.focus();
    show(start);
}

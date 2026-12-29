// Choosing photos: click them, with Shift everything in between, or draw a box with the mouse.
// In Clean up you choose what you keep; elsewhere what is moved, exported or deleted together.
// In Review, Clean up and Trips ([data-flip]) the tick chooses, a normal click shows the photo large, and a box flips the choice.
const selectButton = document.getElementById("select");
const together = document.getElementById("together");
const picking = Boolean(document.querySelector(".tidy"));
const always = together?.dataset.always !== undefined; // in a trip you always choose
const choosing = () => always || document.body.classList.contains("selecting");
const selectBoxes = (root = document) => [...root.querySelectorAll(".select")];
const chosenBoxes = () => selectBoxes().filter((box) => box.checked);

/** Tells the rest of the page that something else was chosen. */
const chosenChanged = () => document.dispatchEvent(new CustomEvent("chosen"));

function setSelecting(on) {
    if (!selectButton || on === document.body.classList.contains("selecting")) return;
    document.body.classList.toggle("selecting", on);
    selectButton.textContent = on ? tr("Done") : tr("Select");
    together.hidden = !on;
    if (!on) for (const box of chosenBoxes()) box.checked = false;
    chosenChanged();
}
selectButton?.addEventListener("click", () => setSelecting(!document.body.classList.contains("selecting")));

if (together) {
    document.addEventListener("chosen", () => {
        const count = chosenBoxes().length;
        const total = document.getElementById("together-count"); // in a trip the count is in [data-flip-count]
        if (total) total.textContent = count;
        for (const button of together.querySelectorAll("[data-delete], [data-needs]")) button.disabled = count === 0;
        together.querySelector("[data-compare]").disabled = count < 2;
    });
    chosenChanged();
}

document.addEventListener("chosen", () => {
    // Clean up tells what is kept instead.
    for (const root of document.querySelectorAll("[data-flip]:not(.tidy)")) {
        const boxes = selectBoxes(root);
        const count = boxes.filter((box) => box.checked).length;
        root.querySelector("[data-flip-count]").textContent = tr("{count} of {total} selected", { count, total: boxes.length });
        root.querySelector("[data-flip-all]").textContent = count === boxes.length ? tr("Select none") : tr("Select all");
    }
});
function flipAll(root) {
    const boxes = selectBoxes(root);
    const on = !boxes.every((box) => box.checked);
    for (const box of boxes) box.checked = on;
    root.setAttribute("data-touched", "");
    chosenChanged();
}
document.addEventListener("click", (event) => {
    if (event.target.closest("[data-flip-all]")) flipAll(event.target.closest("[data-flip]"));
});
// The key for all or none. In Review it belongs to the active series (review.js), here to the group you point at.
document.addEventListener("keydown", (event) => {
    if (event.repeat || busyTyping(event) || pressed(event) !== shortcuts.all || document.querySelector(".group")) return;
    const roots = document.querySelectorAll("[data-flip]");
    const root = roots.length === 1 ? roots[0] : document.querySelector("[data-flip]:hover") ?? document.activeElement.closest("[data-flip]");
    if (root) flipAll(root);
});

// Back in Review, what you had unticked is still unticked. A series can have lost a photo by then, so the photos count.
// Clean up and Trips remember their own choice, below.
const flipBoxes = () => (picking || always ? [] : selectBoxes().filter((box) => box.closest("[data-flip]")));
const photosOf = (box) => box.value.split(":").pop().split(",");
if (returned && flipBoxes().length) {
    const { path, photos } = JSON.parse(sessionStorage.getItem("unticked")) ?? {};
    if (path === location.pathname) {
        for (const box of flipBoxes()) box.checked = !photosOf(box).some((photo) => photos.includes(photo));
        chosenChanged();
    }
}
addEventListener("pagehide", () => {
    const boxes = flipBoxes();
    const photos = boxes.filter((box) => !box.checked).flatMap(photosOf);
    if (boxes.length) sessionStorage.setItem("unticked", JSON.stringify({ path: location.pathname, photos }));
});

// The choice is still there when you come back, or when something was wrong with it, such as the name of the bird.
let sent = false;
if (together) {
    const nameOf = (box) => `${box.name}${box.value}`;
    const kept = JSON.parse(sessionStorage.getItem(`choice:${spot}`));
    const wrong = document.querySelector("#toast .error");
    const again = new Set(returned && kept && (!kept.sent || wrong) ? kept.chosen : []);
    const choose = () => {
        for (const box of again.size ? selectBoxes() : []) if (again.delete(nameOf(box))) box.checked = true;
        chosenChanged();
    };
    if (again.size) setSelecting(true);
    choose();
    // In Photos the list comes later, and it changes when you filter.
    const list = document.getElementById("photos");
    if (list) new MutationObserver(choose).observe(list, { childList: true });
    document.addEventListener("chosen", () => (sent = false));
    together.addEventListener("submit", () => (sent = true));
    addEventListener("pagehide", () => sessionStorage.setItem(`choice:${spot}`, JSON.stringify({ sent, chosen: chosenBoxes().map(nameOf) })));
}

// While selecting, a click on the photo chooses it instead of showing it large. With [data-flip] only the tick does, or a click with a key.
let lastBox = null;
document.addEventListener("click", (event) => {
    const flip = event.target.closest("[data-flip]");
    if (!flip && !choosing()) return;
    const item = event.target.closest(".photos > li");
    const box = item?.querySelector(".select");
    if (!box || event.target.closest(".heart, a, .links, .drawing")) return;
    if (flip && event.target !== box && !(event.shiftKey || event.ctrlKey || event.metaKey)) return;
    item.closest(".tidy")?.setAttribute("data-touched", "");
    if (event.target !== box) {
        event.preventDefault();
        event.stopPropagation();
        box.checked = !box.checked;
        item.querySelector(".thumb")?.focus({ preventScroll: true });
    }
    if (event.shiftKey && lastBox) {
        const boxes = selectBoxes(flip ? item.parentElement : document);
        const [from, to] = [boxes.indexOf(lastBox), boxes.indexOf(box)].sort((a, b) => a - b);
        if (from >= 0) for (const between of boxes.slice(from, to + 1)) between.checked = box.checked;
    }
    lastBox = box;
    chosenChanged();
}, true);

document.addEventListener("keydown", (event) => {
    if (picking || !choosing() || busyTyping(event)) return;
    const key = pressed(event);
    const remove = together.querySelector("[data-delete]");
    if (key === "Escape" && !always) setSelecting(false);
    else if (key === "Escape") {
        if (chosenBoxes().length === 0) return;
        for (const box of chosenBoxes()) box.checked = false;
        chosenChanged();
    } else if (remove && (key === "Delete" || key === "Backspace" || key === "Mod+Backspace")) remove.click();
    else if (key === "Mod+a") {
        for (const box of selectBoxes()) box.checked = true;
        chosenChanged();
    } else return;
    event.preventDefault();
});

// Drawing a box. It starts on an empty spot, or with Shift on a photo, and turns selecting on by itself.
const EDGE = 60; // this close to the edge the page scrolls along
let lasso = null;
const blank = "html, body, main, .page, section, #content, #page-heading, .tidy, [data-flip], .photos, .photos > li, .photos > li > :not(a, button, input), .thumb, .thumb *";

if (selectButton || document.querySelector("[data-flip]")) {
    document.addEventListener("dragstart", (event) => event.target.closest?.(".photos") && event.preventDefault());
    document.addEventListener("pointerdown", (event) => {
        if (event.pointerType !== "mouse" || event.button !== 0 || !event.target.matches?.(blank)) return;
        // In the app window you drag a photo itself out of the app (dragout.js), so there a box starts beside the photos.
        if (!event.shiftKey && photoToDrag(event.target)) return;
        // A box stays within its series. A trip is one list, so there it can also start beside the photos.
        const flip = event.target.closest("[data-flip]") ?? (always ? document.querySelector("[data-flip]") : null);
        if (event.target.closest(".drawing") || !(flip || selectButton)) return;
        // The scrollbar belongs to the page, but you do not draw a box with it.
        if (event.clientX >= document.documentElement.clientWidth || selectBoxes().length === 0) return;
        lasso = { flip, x: event.pageX, y: event.pageY, clientX: event.clientX, clientY: event.clientY, frame: null };
    });
    document.addEventListener("pointermove", (event) => {
        if (!lasso) return;
        // The button was released outside the window.
        if (event.buttons === 0) return endLasso();
        Object.assign(lasso, { clientX: event.clientX, clientY: event.clientY });
        if (!lasso.frame && Math.hypot(event.pageX - lasso.x, event.pageY - lasso.y) > 6) startLasso();
        if (lasso.frame) drawLasso();
    });
    document.addEventListener("pointerup", endLasso);
    document.addEventListener("pointercancel", endLasso);
    document.addEventListener("selectstart", (event) => lasso && event.preventDefault());
}

/** Where the photos are on the page. */
function placeLasso() {
    for (const each of lasso.items) {
        const item = each.box.closest("li");
        const place = (item.querySelector(".thumb, .no-photo") ?? item).getBoundingClientRect();
        Object.assign(each, { left: place.left + scrollX, right: place.right + scrollX, top: place.top + scrollY, bottom: place.bottom + scrollY });
    }
}
// In Photos the page can become a little longer while you scroll along (gallery.ts).
document.addEventListener("filled", ({ detail: by }) => {
    if (!lasso) return;
    lasso.y += by;
    if (lasso.frame) placeLasso();
});

function startLasso() {
    setSelecting(true);
    lasso.items = selectBoxes(lasso.flip ?? document).map((box) => ({ box, before: box.checked }));
    placeLasso();
    lasso.items = lasso.items.filter((item) => item.right > item.left);
    lasso.frame = document.body.appendChild(make("div", { className: "lasso" }));
    document.body.classList.add("lassoing");
    const slide = () => {
        if (!lasso?.frame) return;
        const { clientY: y } = lasso;
        const speed = y < EDGE ? y - EDGE : y > innerHeight - EDGE ? y - innerHeight + EDGE : 0;
        if (speed) {
            scrollBy(0, Math.max(-EDGE, Math.min(EDGE, speed)) / 2.5);
            drawLasso();
        }
        requestAnimationFrame(slide);
    };
    requestAnimationFrame(slide);
}

function drawLasso() {
    const page = document.documentElement;
    const x = Math.max(0, Math.min(page.clientWidth, lasso.clientX)) + scrollX;
    const y = Math.max(0, Math.min(page.scrollHeight, lasso.clientY + scrollY));
    const [left, right] = [Math.min(lasso.x, x), Math.max(lasso.x, x)];
    const [top, bottom] = [Math.min(lasso.y, y), Math.max(lasso.y, y)];
    Object.assign(lasso.frame.style, { left: `${left}px`, top: `${top}px`, width: `${right - left}px`, height: `${bottom - top}px` });
    let changed = false;
    for (const item of lasso.items) {
        const inside = item.left < right && item.right > left && item.top < bottom && item.bottom > top;
        // What was already chosen stays chosen; what falls outside the box again does not.
        const on = lasso.flip ? item.before !== inside : item.before || inside;
        if (on !== item.box.checked) item.box.closest(".tidy")?.setAttribute("data-touched", "");
        changed ||= on !== item.box.checked;
        item.box.checked = on;
    }
    if (changed) chosenChanged();
}

function endLasso() {
    if (lasso?.frame) {
        lasso.frame.remove();
        document.body.classList.remove("lassoing");
        // After releasing, a click sometimes follows, and it must not choose anything.
        const swallow = (event) => {
            event.preventDefault();
            event.stopImmediatePropagation();
        };
        addEventListener("click", swallow, { capture: true, once: true });
        setTimeout(() => removeEventListener("click", swallow, { capture: true }));
    }
    lasso = null;
}

// After a button you are where you were again.
for (const form of document.querySelectorAll("#together, .tidy")) {
    form.addEventListener("submit", () => sessionStorage.setItem("back", "1"));
}

// Deleting asks once.
together?.querySelector("[data-delete]")?.addEventListener("click", (event) => {
    event.preventDefault();
    const boxes = chosenBoxes();
    if (boxes.length) askToDelete(event.currentTarget, boxes);
});

function askToDelete(button, boxes) {
    const photos = trn(boxes.length, "{count} photo", "{count} photos");
    document.dispatchEvent(new CustomEvent("fill", { detail: boxes.map((box) => box.closest("li")) }));
    const has = (selector) => boxes.filter((box) => box.closest("li").querySelector(selector)).length;
    const hearts = has('.heart[aria-pressed="true"]');
    const good = has('.thumb[data-good="1"]');
    const online = boxes.filter((box) => box.name === "online").length;
    const special = [hearts && tr("{count} with a heart", { count: hearts }), good && trn(good, "{count} good photo", "{count} good photos")].filter(Boolean).join(tr(" and "));
    const name = together.dataset.trash;
    const lines = [special && tr("This includes {what}.", { what: special }), online && trn(online, "{count} only found online: it stays on the website itself.",
        "{count} only found online: they stay on the website itself."),
        online < boxes.length && tr("A RAW file of the same photo goes along.")].filter(Boolean);
    const confirm = make("button", { type: "button", className: "button danger" }, tr("Move to the {bin}", { bin: name }));
    const cancel = make("button", { type: "button", className: "button plain" }, tr("Cancel"));
    const dialog = make("dialog", { className: "ask" }, make("h2", {}, tr("Move {photos} to the {bin}?", { photos, bin: name })),
        ...lines.map((line) => make("p", {}, line)), make("div", { className: "row" }, cancel, confirm));
    cancel.addEventListener("click", () => dialog.close());
    confirm.addEventListener("click", () => {
        cancel.disabled = confirm.disabled = true;
        confirm.textContent = tr("Moving…");
        together.requestSubmit(button);
    });
    // While deleting you can no longer cancel.
    dialog.addEventListener("cancel", (event) => cancel.disabled && event.preventDefault());
    dialog.addEventListener("close", () => dialog.remove());
    dialog.addEventListener("keydown", (event) => {
        closeOnEscape(event, dialog);
        event.stopPropagation();
    });
    document.body.append(dialog);
    dialog.showModal();
    cancel.focus();
}
// A star from the large view counts in that question.
document.addEventListener("good", ({ detail: { key, on } }) => {
    for (const heart of document.querySelectorAll(`.photos [data-heart="${key}"]`)) {
        const thumb = heart.parentElement.querySelector(".thumb");
        if (thumb) thumb.dataset.good = on ? "1" : "0";
    }
});

// Clean up: you tick what you keep. What you chose in the other groups stays when the page changes.
const tidyPage = new URLSearchParams(location.search);
tidyPage.delete("p");
const tidyKey = `kept:${location.pathname}?${tidyPage}`;
if (picking) {
    const kept = JSON.parse(sessionStorage.getItem(tidyKey)) ?? {};
    for (const group of document.querySelectorAll(".tidy")) {
        const boxes = selectBoxes(group);
        if (!boxes.every((box) => box.value in kept)) continue;
        for (const box of boxes) box.checked = kept[box.value];
        group.setAttribute("data-touched", "");
    }
    addEventListener("pagehide", () => {
        for (const box of document.querySelectorAll(".tidy[data-touched] .select")) kept[box.value] = box.checked;
        sessionStorage.setItem(tidyKey, JSON.stringify(kept));
    });
}
for (const group of document.querySelectorAll(".tidy")) setupPick(group);

function setupPick(group) {
    const boxes = selectBoxes(group);
    const words = group.dataset.words ?? tr("{kept} kept, {rest} set aside");
    const show = () => {
        const kept = boxes.filter((box) => box.checked).length;
        group.querySelector("[data-kept]").textContent = kept ? tr(words, { kept, rest: boxes.length - kept }) : tr("Choose what to keep");
        group.querySelector("[data-rest]").disabled = kept === 0 || kept === boxes.length;
    };
    document.addEventListener("chosen", show);
    show();
    // Measured before? Then the page came with the suggestion.
    if (group.querySelector("[data-sharpest]:not([hidden])")) return;
    // For nearly identical photos we suggest the sharpest, unless you already chose or there is a good one.
    const measure = async () => {
        const photos = new URLSearchParams(boxes.map((box) => ["photo", box.value]));
        const { photo } = await fetch(group.dataset.sharpestUrl, { method: "POST", body: photos }).then((response) => response.json());
        const best = boxes.find((box) => box.value === String(photo));
        if (!best) return;
        best.closest("li").querySelector("[data-sharpest]").hidden = false;
        if ("choose" in group.dataset && !("touched" in group.dataset) && !boxes.some((box) => box.checked)) {
            best.checked = true;
            chosenChanged();
        }
    };
    // Only when the group is nearly in view, because measuring reads the large photos.
    const near = new IntersectionObserver(([entry]) => {
        if (!entry.isIntersecting) return;
        near.disconnect();
        measure().catch(() => {});
    }, { rootMargin: "50%" });
    near.observe(group);
}

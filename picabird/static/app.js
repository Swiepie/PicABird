// Searching species while you type, and choosing which ones you see and in what order.
const filter = document.getElementById("species-filter");
const speciesShow = document.getElementById("species-show");
const speciesOrder = document.getElementById("species-order");
const speciesCards = [...document.querySelectorAll("[data-name]")]; // by name, the ones without a photo last
const SPECIES_ORDERS = {
    seen: (a, b) => b.seen.localeCompare(a.seen),
    sightings: (a, b) => b.sightings - a.sightings,
    photos: (a, b) => b.photos - a.photos,
    // Without a family last.
    family: (a, b) => !a.family - !b.family || a.family.localeCompare(b.family, document.documentElement.lang),
};
function searchSpecies() {
    const text = filter.value.trim().toLowerCase();
    const only = speciesShow.value;
    for (const item of speciesCards) {
        item.hidden = !item.dataset.name.includes(text) || (only !== "" && !item.dataset.is.split(" ").includes(only));
    }
    const shown = speciesCards.filter((item) => !item.hidden).length;
    const total = speciesCards.length;
    document.getElementById("species-count").textContent =
        shown === total ? total : tr("{number} of {total}", { number: shown, total });
    document.getElementById("no-species").hidden = shown > 0 || total === 0;
}
function sortSpecies() {
    const order = SPECIES_ORDERS[speciesOrder.value];
    const cards = order ? speciesCards.toSorted((a, b) => order(a.dataset, b.dataset)) : speciesCards;
    document.querySelector(".cards").append(...cards);
}
if (filter) {
    filter.addEventListener("input", searchSpecies);
    for (const [select, key, apply] of [[speciesShow, "species-show", searchSpecies], [speciesOrder, "species-order", sortSpecies]]) {
        select.value = localStorage.getItem(key) ?? "";
        if (select.selectedIndex < 0) select.value = "";
        select.addEventListener("change", () => {
            localStorage.setItem(key, select.value);
            apply();
        });
    }
    if (speciesOrder.value) sortSpecies();
}

// A list drawn by controls.css is only as wide as what is chosen in it. This makes it as wide as its longest choice, so nothing beside it moves.
for (const select of CSS.supports("appearance", "base-select") ? document.querySelectorAll("select") : []) {
    select.style.appearance = "none";
    select.style.minWidth = `${select.offsetWidth / parseFloat(getComputedStyle(select).fontSize)}em`;
    select.style.appearance = "";
}

// Enter in the field chooses the typed bird, not the first button (the top suggestion).
document.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !event.target.matches?.('input[name="species"]')) return;
    event.preventDefault();
    event.target.form.requestSubmit(event.target.parentElement.closest(".row, form").querySelector(".button"));
});

// Comparing: a click at the bottom puts that photo next to the large one, on the same page.
const beside = document.getElementById("beside");
for (const choice of document.querySelectorAll("[data-beside]")) {
    choice.addEventListener("click", () => {
        for (const other of document.querySelectorAll("[data-beside]")) {
            other.setAttribute("aria-pressed", String(other === choice));
        }
        const { src, caption, page } = choice.dataset;
        beside.hidden = false;
        beside.parentElement.classList.remove("single");
        const thumb = beside.querySelector(".thumb");
        Object.assign(thumb.dataset, { large: src, caption, page });
        Object.assign(thumb.querySelector("img"), { src, alt: caption });
        beside.querySelector(".about").textContent = caption;
        const link = beside.querySelector("a");
        link.href = page;
        link.target = page.startsWith("https:") ? "_blank" : "";
        beside.parentElement.scrollIntoView({ block: "start" });
    });
}

// Back on a page you are where you were, also if the photos are added later.
const spot = `place:${location.pathname}${location.search}`;
const returned = sessionStorage.getItem("back") || performance.getEntriesByType("navigation")[0]?.type === "back_forward";
sessionStorage.removeItem("back");
/** Photos in a long list. Their place on the page can differ a little next time (gallery.ts), so the photo itself counts. */
const listed = () => [...document.querySelectorAll("#photos > li:has(> .select)")];
const photoOf = (item) => `${item.querySelector(".select").name}${item.querySelector(".select").value}`;
addEventListener("pagehide", () => {
    sessionStorage.setItem(spot, scrollY);
    const first = scrollY > 0 && listed().find((item) => item.getBoundingClientRect().bottom > 0);
    sessionStorage.setItem(`photo:${spot}`, JSON.stringify(first ? [photoOf(first), first.getBoundingClientRect().top] : []));
});
addEventListener("pageshow", () => sessionStorage.removeItem("back"));
if (filter) {
    // Before scrolling, because it decides how long the page is.
    if (returned) filter.value = sessionStorage.getItem("species-search") ?? "";
    searchSpecies();
    addEventListener("pagehide", () => sessionStorage.setItem("species-search", filter.value));
}
if (returned && Number(sessionStorage.getItem(spot)) && !document.querySelector("[data-wanted]")) {
    const wanted = Number(sessionStorage.getItem(spot));
    const [photo, top] = JSON.parse(sessionStorage.getItem(`photo:${spot}`)) ?? [];
    const watch = new ResizeObserver(() => {
        const same = photo && listed().find((item) => photoOf(item) === photo);
        if (same) {
            scrollBy(0, same.getBoundingClientRect().top - top);
            return watch.disconnect();
        }
        if (document.documentElement.scrollHeight - innerHeight < wanted) return;
        scrollTo(0, wanted);
        watch.disconnect();
    });
    watch.observe(document.body);
    // If you scroll yourself, the page is yours.
    for (const type of ["wheel", "pointerdown", "keydown"]) addEventListener(type, () => watch.disconnect(), { once: true });
}
const back = document.querySelector("a.back:not([hidden])");
back?.addEventListener("click", () => sessionStorage.setItem("back", "1"));

// The arrow takes you back to the page you came from, also after a change. The trail holds the pages on the way here;
// a page without an arrow, such as those in the menu, starts a new one.
const here = location.pathname + location.search;
const photoHere = /^\/photo\/(\d+)/.exec(location.pathname)?.[1];

/** Another tab of the same page, or the next photo, is not a step of its own. */
function placeOf(url) {
    if (/^\/photo\/\d+\/series/.test(url)) return "series";
    if (url.startsWith("/photo/")) return "photo";
    return url.startsWith("/location?") ? url : url.split("?")[0];
}

/** Adds this page to the trail, and returns the page before it. */
function followTrail() {
    let trail = back ? JSON.parse(sessionStorage.getItem("trail")) ?? [] : [];
    const before = trail.findIndex(({ url }) => url === here);
    if (before >= 0) trail = trail.slice(0, before);
    else if (trail.length && placeOf(trail.at(-1).url) === placeOf(here)) trail.pop();
    const from = trail.at(-1);
    // In Review the photo says where you were, because the series may be on another page by then.
    if (photoHere && from && !from.photo && placeOf(from.url) === "/review") {
        Object.assign(from, { url: `/review?photo=${photoHere}`, photo: photoHere });
    }
    const save = () => {
        const title = document.title.replace(/ · PicABird$/, "");
        sessionStorage.setItem("trail", JSON.stringify([...trail, { url: here, title }].slice(-30)));
    };
    save();
    // Some pages only get their title once the data is there.
    addEventListener("pagehide", save, { once: true });
    return from;
}
const cameFrom = followTrail();
addEventListener("pageshow", (event) => event.persisted && followTrail());
if (back && cameFrom) {
    back.href = cameFrom.url;
    back.title = tr("Back to {page}", { page: cameFrom.title });
    back.setAttribute("aria-label", back.title);
}
if (photoHere) {
    // From Review you also go back once you have chosen the bird.
    const review = cameFrom?.url === "/review/sure" ? "sure" : cameFrom?.photo;
    for (const form of review ? document.querySelectorAll("main form") : []) {
        form.append(make("input", { type: "hidden", name: "review", value: review }));
        form.addEventListener("submit", () => sessionStorage.setItem("back", "1"));
    }
}

// The notes of a photo save themselves.
const notes = document.querySelector("[data-autosave]");
if (notes) {
    const field = notes.querySelector("textarea");
    const status = notes.querySelector("[role=status]");
    let saved = field.value;
    let timer;
    const save = async () => {
        clearTimeout(timer);
        const text = field.value;
        if (text === saved) return;
        saved = text;
        try {
            const response = await fetch(location.pathname, { method: "POST", body: new URLSearchParams({ action: "notes", notes: text }), keepalive: true });
            if (!response.ok) throw new Error(response.status);
            status.textContent = tr("Saved.");
        } catch {
            saved = null;
            status.textContent = tr("Saving failed. Restart the app.");
        }
    };
    field.addEventListener("input", () => {
        status.textContent = "";
        clearTimeout(timer);
        timer = setTimeout(save, 1000);
    });
    field.addEventListener("change", save);
    addEventListener("pagehide", save);
}

// Something typed in a form that you still have to save? Then a link asks first.
const unsaved = () => [...document.querySelectorAll("[data-guard]")].some((form) =>
    [...form.elements].some((field) => "defaultValue" in field && field.value !== field.defaultValue));
let leaving = false;
document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a[href]");
    if (!link || leaving || link.target === "_blank" || event.ctrlKey || event.metaKey || !unsaved()) return;
    event.preventDefault();
    event.stopPropagation();
    const stay = make("button", { type: "button", className: "button plain" }, tr("Stay"));
    const leave = make("button", { type: "button", className: "button" }, tr("Leave"));
    const dialog = make("dialog", { className: "ask" }, make("h2", {}, tr("Leave without saving?")),
        make("p", {}, tr("What you typed has not been saved yet.")), make("div", { className: "row" }, stay, leave));
    stay.addEventListener("click", () => dialog.close());
    dialog.addEventListener("keydown", (event) => closeOnEscape(event, dialog));
    leave.addEventListener("click", () => {
        leaving = true;
        dialog.close();
        link.click();
    });
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
    stay.focus();
}, true);

// Progress of downloading, which runs alongside the other tasks.
const online = document.getElementById("online");
if (online?.dataset.running === "true") {
    const timer = setInterval(async () => {
        const state = await fetch(online.dataset.url).then((response) => response.json()).catch(() => null);
        if (!state) return;
        document.getElementById("online-bar").value = state.done;
        document.getElementById("online-done").textContent = state.done;
        if (state.running) return;
        clearInterval(timer);
        document.getElementById("online-problem").textContent = state.problem || tr("Done.");
        const button = online.querySelector("button");
        // Stopped before everything was in? Then you can try again right away.
        if (state.done === state.total) button.remove();
        else Object.assign(button, { value: "on", textContent: tr("Try again"), className: "button" });
    }, 2000);
}

// Progress of the task in the background.
const job = document.getElementById("job");
if (job?.dataset.running === "true") {
    const bar = document.getElementById("job-bar");
    const text = document.getElementById("job-text");
    const timer = setInterval(async () => {
        try {
            const state = await (await fetch(job.dataset.url)).json();
            if (!state.running) {
                clearInterval(timer);
                location.reload();
                return;
            }
            if (state.total) {
                bar.max = state.total;
                bar.value = state.done;
            }
            text.textContent = state.total ? tr("{task}: {number} of {total}", { task: state.title, number: state.done, total: state.total }) : `${state.title}…`;
        } catch {
            clearInterval(timer);
            text.textContent = tr("The app has stopped. Start it again.");
        }
    }, 700);
}

// A photo dropped beside the right place must not replace the page.
for (const type of ["dragover", "drop"]) document.addEventListener(type, (event) => event.preventDefault());

// Keys, as chosen in Settings. "Mod" is Ctrl, or Cmd on a Mac.
// Do not call this "keys": pywebview itself uses that name in the window.
const shortcuts = JSON.parse(document.body.dataset.keys ?? "{}");
const onMac = navigator.platform.startsWith("Mac");

/** The pressed key as text, for example "1", "Mod+z" or "ArrowRight". Empty if there is none. */
function pressed(event) {
    if (event.altKey || ["Control", "Shift", "Meta", "Alt", "Dead", "CapsLock"].includes(event.key)) return "";
    const mod = event.ctrlKey || event.metaKey ? "Mod+" : "";
    // On a Belgian keyboard the digit row gives another character without Shift.
    const digit = /^Digit(\d)$/.exec(event.code)?.[1];
    if (digit) return mod + digit;
    const single = event.key.length === 1;
    const shift = event.shiftKey && (!single || /[a-z]/i.test(event.key)) ? "Shift+" : "";
    return mod + shift + (single ? event.key.toLowerCase() : event.key);
}

/** A Mac beeps at a key that the page does not claim. So claim the letters and digits you can press here, also while held down. */
function claim(event) {
    const key = pressed(event);
    // Keys such as the arrows and Enter also scroll and press buttons, so those are up to the page itself.
    if (/^(Shift\+)?\S$/.test(key) && Object.values(shortcuts).includes(key)) event.preventDefault();
}

/** Escape already closes a dialog by itself, but then a Mac beeps. So here the page does it. */
function closeOnEscape(event, dialog) {
    if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
    event.preventDefault();
    event.stopPropagation();
    if (!event.repeat && dialog.dispatchEvent(new Event("cancel", { cancelable: true }))) dialog.close();
}

function keyLabel(key) {
    const names = { ArrowRight: "→", ArrowLeft: "←", ArrowUp: "↑", ArrowDown: "↓", Mod: onMac ? "⌘" : "Ctrl", Shift: onMac ? "⇧" : "Shift", Backspace: "⌫" };
    // A plus sign can also be the key itself.
    return key.split(/(?<=.)\+(?=.)/).map((part) => names[part] ?? (part.length === 1 ? part.toUpperCase() : part)).join(onMac ? "" : "+");
}

function showKeys(root = document) {
    for (const item of root.querySelectorAll("[data-key]")) item.textContent = keyLabel(shortcuts[item.dataset.key]);
}
showKeys();

/** Is someone typing, or is a large photo open? Then letters are not commands. */
const busyTyping = (event) =>
    Boolean(document.querySelector("dialog[open]")) ||
    Boolean(event.target.closest?.('input:not([type="checkbox"], [type="range"], [type="color"]), textarea, select'));

// On Windows a click gives a button, tick, slider or list the focus, and then it takes the next key. On a Mac it does not.
// So everywhere: the focus goes to the photo it belongs to, to the open dialog, or to nothing.
const topDialog = () => [...document.querySelectorAll("dialog[open]")].at(-1);
let byMouse = false;

function releaseFocus(control) {
    const photo = control.closest(".photos > li")?.querySelector(".thumb");
    const holder = photo ?? control.closest("dialog");
    if (holder) holder.focus({ preventScroll: true });
    else document.activeElement?.blur();
}

addEventListener("pointerdown", () => (byMouse = true), true);
document.addEventListener("mousedown", (event) => {
    const control = event.target.closest?.('button, input[type="checkbox"], input[type="radio"], label.tick');
    if (!control || control.matches(".thumb, .card") || event.button !== 0) return;
    event.preventDefault(); // a click still follows, but without the focus
    releaseFocus(control);
});
// A slider and a list need the focus while you use them.
for (const type of ["change", "click"]) {
    document.addEventListener(type, (event) => {
        const once = type === "change" ? 'select, input[type="range"], input[type="checkbox"]' : 'input[type="range"], input[type="checkbox"]';
        if (byMouse && event.target.matches?.(once) && event.target === document.activeElement) releaseFocus(event.target);
    });
}

/** Where a key belongs if it arrives at the wrong place, otherwise nothing. */
function rightPlace({ target, key }) {
    // If the button with the focus disappears from a dialog, the keys arrive at the page behind it.
    if (target === document.body) return topDialog();
    // A list you opened with the mouse and closed again without another choice still has the focus.
    const closed = byMouse && target.matches?.("select") && CSS.supports("selector(:open)") && !target.matches(":open");
    if (!closed || key === "Tab") return null;
    releaseFocus(target);
    return target.closest("dialog") ?? document.body;
}
addEventListener("keydown", (event) => {
    const place = rightPlace(event);
    byMouse = false;
    if (!place) return;
    event.stopImmediatePropagation();
    if (place !== document.body) place.focus();
    if (!place.dispatchEvent(new KeyboardEvent("keydown", event)) || event.target !== document.body) event.preventDefault();
}, true);

/** Short notice at the bottom, with a button to undo if possible. */
function toast(messages) {
    document.getElementById("toast")?.remove();
    if (messages.length === 0) return;
    const box = document.createElement("div");
    box.id = "toast";
    box.setAttribute("role", "status");
    for (const [category, text] of messages) {
        const line = document.createElement("div");
        line.className = category === "error" || category === "unknown" ? "error" : "";
        // With these two, `text` is a pair: see base.html.
        if (category === "link") line.append(make("a", { href: text[1] }, text[0]));
        else if (category === "unknown") {
            const add = make("button", { type: "button", className: "link" }, tr("Add as a new species"));
            add.dataset.newSpecies = text[1];
            line.append(text[0], " ", add);
        } else line.textContent = text;
        if (category === "undo") {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "link";
            button.textContent = `${tr("Undo")} (${keyLabel(shortcuts.undo)})`;
            button.addEventListener("click", undo);
            line.append(" ", button);
        }
        box.append(line);
    }
    document.body.append(box);
    clearToast();
}

/** In Review the notice stays, for the undo button. An error stays too. */
function clearToast() {
    const box = document.getElementById("toast");
    if (!box || document.getElementById("groups") || box.querySelector(".error")) return;
    const leave = () => (box.matches(":hover, :focus-within") ? setTimeout(leave, 2000) : box.remove());
    setTimeout(leave, 8000);
}
clearToast();
// What was said just before the page changed.
const said = sessionStorage.getItem("messages");
sessionStorage.removeItem("messages");
if (said) toast(JSON.parse(said));

// A bird that is not in the list yet: the button in the notice adds it, and then makes the same choice again.
const birdFields = () => [...document.querySelectorAll('main input[name="species"]')];
const unknownBird = document.querySelector("[data-new-species]");
if (unknownBird && birdFields().length === 1) birdFields()[0].value = unknownBird.dataset.newSpecies;
document.addEventListener("click", (event) => {
    const name = event.target.closest?.("[data-new-species]")?.dataset.newSpecies;
    const field = name && birdFields().find((each) => each.value.trim() === name);
    if (!field) return;
    const extra = make("input", { type: "hidden", name: "add_species", value: "1" });
    field.form.append(extra);
    field.form.requestSubmit(field.parentElement.closest(".row, form").querySelector(".button"));
    extra.remove();
});

let undoing = false;
async function undo() {
    if (undoing) return;
    undoing = true;
    try {
        const response = await fetch(document.body.dataset.undoUrl, { method: "POST", headers: { Accept: "application/json" } });
        const { done, text, url, photos } = await response.json();
        if (!done) toast([["message", text]]);
        // In Review and Add you go back to the photo; elsewhere you stay where you were.
        else if (url && location.pathname === "/review") location.href = url;
        else if (url && location.pathname.startsWith("/add")) {
            location.href = photos.length > 1 ? `/add/together?${photos.map((id) => `photo=${id}`).join("&")}` : `/add/${photos[0]}`;
        }
        else {
            sessionStorage.setItem("back", "1");
            location.reload();
        }
    } catch {
        toast([["error", tr("Could not undo that.")]]);
    } finally {
        undoing = false;
    }
}

document.addEventListener("submit", (event) => {
    if (!event.target.matches("[data-undo]")) return;
    event.preventDefault();
    undo();
});
document.addEventListener("keydown", (event) => {
    if (event.repeat || busyTyping(event) || pressed(event) !== shortcuts.undo) return;
    event.preventDefault();
    undo();
});

// Back, like the arrow at the top. On the window, so that everything that is open on the page goes first.
addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.repeat || event.isComposing || document.querySelector("dialog[open]")) return;
    if (busyTyping(event)) {
        if (event.key === "Escape") {
            event.preventDefault(); // otherwise a Mac beeps
            event.target.blur();
        }
        return;
    }
    if (pressed(event) !== shortcuts.back) return;
    // Right after choosing a bird you are among the sure suggestions again. Pressing the key then must not take you away.
    const notice = location.pathname === "/review/sure" && document.getElementById("toast");
    if (notice) {
        event.preventDefault();
        notice.remove();
        return;
    }
    const open = document.querySelector(".drawing [data-draw]") ?? document.querySelector("a.back:not([hidden])");
    if (!open) return;
    event.preventDefault();
    open.click();
});
// After everything that looks whether a key was already used.
addEventListener("keydown", (event) => {
    if (!event.defaultPrevented && !busyTyping(event)) claim(event);
});

// When opened, the app looks for new photos itself. If it finds any, you see that on every page.
async function waitForNews() {
    const answer = await fetch(document.body.dataset.newsUrl, { method: "POST" })
        .then((response) => response.json())
        .catch(() => null);
    if (!answer) return;
    if (answer.wait) setTimeout(waitForNews, 1500);
    if (!answer.text) return;
    toast([["message", answer.text]]);
    const link = document.querySelector('.sidebar a[href="/review"]');
    let count = link.querySelector(".count");
    if (!count && answer.waiting) {
        count = make("span", { className: "count" });
        link.append(" ", count);
    }
    if (count) count.textContent = answer.waiting;
}
if (document.body.dataset.newsUrl) void waitForNews();

// Hearts: wherever the same photo appears, the heart changes too.
function showHeart(key, on) {
    for (const button of document.querySelectorAll(`[data-heart="${key}"]`)) button.setAttribute("aria-pressed", String(on));
    document.dispatchEvent(new CustomEvent("heart", { detail: { key, on } }));
}

async function toggleHeart(button) {
    const key = button.dataset.heart;
    const on = button.getAttribute("aria-pressed") !== "true";
    showHeart(key, on);
    if (on && !calm.matches) button.firstElementChild.animate({ scale: [1, 1.35, 1] }, { duration: 200, easing: "ease-out" });
    try {
        const response = await fetch(document.body.dataset.heartUrl + key, { method: "POST", body: new URLSearchParams({ on: on ? "1" : "0" }) });
        if (!response.ok) throw new Error(response.status);
    } catch {
        showHeart(key, !on);
        toast([["error", tr("The heart could not be saved.")]]);
    }
}

document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-heart]");
    if (button) toggleHeart(button);
});
document.addEventListener("keydown", (event) => {
    if (event.repeat || busyTyping(event) || pressed(event) !== shortcuts.heart) return;
    const button = document.activeElement.closest(".thumb")?.parentElement.querySelector(":scope > .heart");
    if (!button) return;
    event.preventDefault();
    toggleHeart(button);
});

// The main photo of a species, on its page and in the large view: always exactly one.
function showMain(key) {
    for (const button of document.querySelectorAll("[data-main]")) button.setAttribute("aria-pressed", String(button.dataset.main === key));
    document.dispatchEvent(new CustomEvent("main", { detail: { key } }));
}

async function setMain(key) {
    const before = document.querySelector('[data-main][aria-pressed="true"]')?.dataset.main;
    showMain(key);
    try {
        const response = await fetch(document.body.dataset.mainUrl + key, { method: "POST" });
        if (!response.ok) throw new Error(response.status);
    } catch {
        showMain(before);
        toast([["error", tr("The main photo could not be saved.")]]);
    }
}

document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-main]");
    if (button) setMain(button.dataset.main);
});

// With the arrow keys from photo to photo; Enter opens them.
document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || busyTyping(event)) return;
    const photo = document.activeElement.closest(".thumb, .card");
    if (event.key === "Enter" && photo?.dataset.large) {
        // Also while selecting, where a click ticks.
        event.preventDefault();
        openThumb(photo);
        return;
    }
    // From the heart or the tick of a photo you go on from that photo.
    const from = photo ?? document.activeElement.closest(".photos > li")?.querySelector(".thumb");
    const next = from ? neighbour(from, event.key) : event.key === "ArrowRight" && firstPhoto();
    if (!next) return;
    event.preventDefault();
    next.focus();
});

const visiblePhotos = (root) =>
    [...root.querySelectorAll(".thumb, .card")].filter((item) => item.offsetParent && !item.closest(".visually-hidden"));

/** The first photo in view. In Review the arrow keys then go to the next series. */
function firstPhoto() {
    // These use the arrow keys themselves.
    if (document.activeElement.matches('input[type="range"], input[type="radio"], .leaflet-container') || document.querySelector(".group")) return null;
    return visiblePhotos(document).find((item) => item.getBoundingClientRect().top >= 0);
}

function neighbour(photo, key) {
    const all = visiblePhotos(photo.closest(".group") ?? document);
    if (key === "ArrowRight") return all[all.indexOf(photo) + 1];
    if (key === "ArrowLeft") return all[all.indexOf(photo) - 1];
    if (key !== "ArrowDown" && key !== "ArrowUp") return null;
    const from = photo.getBoundingClientRect();
    const down = key === "ArrowDown";
    const middle = (box) => box.left + box.width / 2;
    // First the nearest row, and in it the photo most directly below or above.
    const distance = (item) => {
        const box = item.getBoundingClientRect();
        const rows = down ? box.top - from.bottom : from.top - box.bottom;
        return rows < -1 ? Infinity : rows * 1000 + Math.abs(middle(box) - middle(from));
    };
    let best = null;
    let shortest = Infinity;
    for (const item of all) {
        const far = item === photo ? Infinity : distance(item);
        if (far < shortest) [best, shortest] = [item, far];
    }
    return best;
}

// What you choose in the menu or in a row of choices lights up at once, also when the page takes a moment. The colour
// behind it slides along, and carries on from there if the next page comes sooner.
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const MARKED = '[aria-current="page"], [aria-pressed="true"]';
const choiceGroups = () => [...document.querySelectorAll(".sidebar, .segments")];
let gliding = null;

/** Where the colour behind this choice is now, measured in its group. */
function placeOfMark(option) {
    const { left, top, right, bottom } = getComputedStyle(option, "::before");
    return {
        left: option.offsetLeft + parseFloat(left), top: option.offsetTop + parseFloat(top),
        right: option.offsetLeft + option.offsetWidth - parseFloat(right), bottom: option.offsetTop + option.offsetHeight - parseFloat(bottom),
    };
}

function glide(option, from) {
    if (calm.matches) return;
    const { offsetLeft: left, offsetTop: top, offsetWidth: width, offsetHeight: height } = option;
    const inset = [from.top - top, left + width - from.right, top + height - from.bottom, from.left - left].map((side) => `${side}px`).join(" ");
    const timing = { duration: 160, easing: "ease-out" };
    gliding = { option, animation: option.animate({ inset: [inset, "0px"] }, { ...timing, pseudoElement: "::before" }) };
    // The text only takes its new colour once there is something behind it.
    option.animate({ color: [getComputedStyle(option.parentElement).color, getComputedStyle(option).color] }, timing);
}

/** Marks this choice instead of the previous one. */
function pick(option) {
    const old = option.closest(".sidebar, .segments").querySelector(MARKED);
    if (old === option) return;
    const from = old && placeOfMark(old);
    if (option.matches("a")) {
        old?.removeAttribute("aria-current");
        option.setAttribute("aria-current", "page");
        // If the browser keeps this page for "back", it must show its own place again.
        addEventListener("pagehide", () => {
            option.removeAttribute("aria-current");
            old?.setAttribute("aria-current", "page");
        }, { once: true });
    } else {
        old?.setAttribute("aria-pressed", "false");
        option.setAttribute("aria-pressed", "true");
    }
    if (from) glide(option, from);
}

// Before the one in pick(), because that one puts the mark back.
addEventListener("pagehide", () => {
    if (gliding?.animation.playState !== "running") return;
    const group = choiceGroups().indexOf(gliding.option.closest(".sidebar, .segments"));
    sessionStorage.setItem("gliding", JSON.stringify({ group, from: placeOfMark(gliding.option) }));
});
const halfway = JSON.parse(sessionStorage.getItem("gliding"));
sessionStorage.removeItem("gliding");
const arriving = halfway && choiceGroups()[halfway.group];
if (!calm.matches && arriving?.querySelector(MARKED)) {
    glide(arriving.querySelector(MARKED), halfway.from);
    if (arriving.matches(".segments")) {
        arriving.style.viewTransitionName = "choice";
        gliding.animation.onfinish = () => (arriving.style.viewTransitionName = "");
    }
}

document.addEventListener("click", (event) => {
    const chosen = event.target.closest?.(".sidebar nav a, .segments a");
    if (!chosen || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey) return;
    pick(chosen);
});
document.addEventListener("submit", (event) => {
    if (event.target.matches(".segments") && event.submitter && !event.defaultPrevented) pick(event.submitter);
});

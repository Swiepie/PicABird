// Searching species while you type.
const filter = document.getElementById("species-filter");
filter?.addEventListener("input", () => {
    const text = filter.value.trim().toLowerCase();
    for (const item of document.querySelectorAll("[data-name]")) item.hidden = !item.dataset.name.includes(text);
});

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

// To the map or the photos of one species: the filters are already filled in.
for (const link of document.querySelectorAll("[data-filter]")) {
    link.addEventListener("click", () => sessionStorage.setItem("filters", link.dataset.filter));
}

// Back on a page you are where you were, also if the photos are added later.
const spot = `place:${location.pathname}${location.search}`;
const returned = sessionStorage.getItem("back") || performance.getEntriesByType("navigation")[0]?.type === "back_forward";
sessionStorage.removeItem("back");
addEventListener("pagehide", () => sessionStorage.setItem(spot, scrollY));
addEventListener("pageshow", () => sessionStorage.removeItem("back"));
if (returned && Number(sessionStorage.getItem(spot)) && !document.querySelector("[data-wanted]")) {
    const wanted = Number(sessionStorage.getItem(spot));
    const watch = new ResizeObserver(() => {
        if (document.documentElement.scrollHeight - innerHeight < wanted) return;
        scrollTo(0, wanted);
        watch.disconnect();
    });
    watch.observe(document.body);
    // If you scroll yourself, the page is yours.
    for (const type of ["wheel", "pointerdown", "keydown"]) addEventListener(type, () => watch.disconnect(), { once: true });
}
const back = document.querySelector("a.back");
back?.addEventListener("click", () => sessionStorage.setItem("back", "1"));

// The arrow of a photo takes you back to the page you came from, also after a change.
const aboutPhoto = /^\/photo\/(\d+)/.exec(location.pathname);
if (!aboutPhoto) {
    const remember = () => sessionStorage.setItem("title", document.title.replace(/ · PicABird$/, ""));
    remember();
    addEventListener("pageshow", remember);
} else if (back) {
    const from = document.referrer && new URL(document.referrer);
    if (from && from.origin === location.origin && !from.pathname.startsWith("/photo/")) {
        // In Review the photo says where you were, because the series may be on another page by then.
        const url = from.pathname === "/review" ? `/review?photo=${aboutPhoto[1]}` : from.pathname + from.search;
        sessionStorage.setItem("came-from", JSON.stringify({ url, title: sessionStorage.getItem("title") }));
    }
    const origin = JSON.parse(sessionStorage.getItem("came-from"));
    if (origin) {
        back.href = origin.url;
        back.title = tr("Back to {page}", { page: origin.title });
        back.setAttribute("aria-label", back.title);
    }
    // From Review you also go back once you have chosen the bird.
    const review = origin?.url === "/review/sure" ? "sure" : /^\/review\?photo=(\d+)$/.exec(origin?.url)?.[1];
    for (const form of review ? document.querySelectorAll("main form") : []) {
        form.append(make("input", { type: "hidden", name: "review", value: review }));
        form.addEventListener("submit", () => sessionStorage.setItem("back", "1"));
    }
}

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

/** Short notice at the bottom, with a button to undo if possible. */
function toast(messages) {
    document.getElementById("toast")?.remove();
    if (messages.length === 0) return;
    const box = document.createElement("div");
    box.id = "toast";
    box.setAttribute("role", "status");
    for (const [category, text] of messages) {
        const line = document.createElement("div");
        line.className = category === "error" ? "error" : "";
        line.textContent = text;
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

let undoing = false;
async function undo() {
    if (undoing) return;
    undoing = true;
    try {
        const response = await fetch(document.body.dataset.undoUrl, { method: "POST", headers: { Accept: "application/json" } });
        const { done, text, url } = await response.json();
        if (!done) toast([["message", text]]);
        // In Review you go back to the photo; elsewhere you stay where you were.
        else if (url && /^\/(review$|add)/.test(location.pathname)) location.href = url;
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
        if (event.key === "Escape") event.target.blur();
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

// With the arrow keys from photo to photo; Enter opens them.
document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || busyTyping(event)) return;
    const photo = document.activeElement.closest(".thumb, .card");
    if (event.key === "Enter" && photo?.dataset.large) {
        // Also while selecting, where a click and the space bar tick.
        event.preventDefault();
        openThumb(photo);
        return;
    }
    const next = photo ? neighbour(photo, event.key) : event.key === "ArrowRight" && firstPhoto();
    if (!next) return;
    event.preventDefault();
    next.focus();
});

const visiblePhotos = (root) =>
    [...root.querySelectorAll(".thumb, .card")].filter((item) => item.offsetParent && !item.closest(".visually-hidden"));

/** The first photo in view. In Review the arrow keys then go to the next series. */
function firstPhoto() {
    if (document.activeElement !== document.body || document.querySelector(".group")) return null;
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

// In a narrow window the sidebar is a bar that scrolls sideways: show the page you are on.
const openPage = document.querySelector('.sidebar [aria-current="page"]');
if (openPage) {
    const sidebar = openPage.closest(".sidebar");
    sidebar.scrollLeft = openPage.getBoundingClientRect().right - sidebar.getBoundingClientRect().left - sidebar.clientWidth / 2;
}

// Reviewing without reloading: a series disappears when it is done, and the next one is up.
const groups = document.getElementById("groups");
let active = null;
let mouseMoved = true; // since the page last moved by itself
let lastDrawn = null; // the photo the key for a box worked on, as long as the mouse stays still

function setActive(group, scroll = false) {
    active?.classList.remove("active");
    active = group ?? null;
    active?.classList.add("active");
    if (!scroll) return;
    active?.scrollIntoView({ block: "start" });
    [mouseMoved, lastDrawn] = [false, null];
}

function step(by) {
    const all = [...groups.children];
    const next = all[all.indexOf(active) + by];
    if (next) {
        document.activeElement.blur();
        return setActive(next, true);
    }
    // Past the last or the first: to the other page, if there is one.
    document.querySelector(by > 0 ? "[data-page-next]" : "[data-page-previous]")?.click();
}

groups.addEventListener("submit", async (event) => {
    event.preventDefault();
    const group = event.target;
    if (group.dataset.busy) return;
    group.dataset.busy = "1";
    group.classList.add("busy");
    try {
        const response = await fetch(group.action, {
            method: "POST",
            body: new FormData(group, event.submitter),
            headers: { Accept: "application/json" },
        });
        if (!response.ok) throw new Error(response.status);
        const answer = await response.json();
        toast(answer.messages);
        for (const count of document.querySelectorAll(".sidebar .count")) {
            count.textContent = answer.waiting;
            count.hidden = !answer.waiting;
        }
        if (!answer.done) return;
        const index = [...groups.children].indexOf(group);
        const template = document.createElement("template");
        template.innerHTML = answer.html;
        group.replaceWith(template.content);
        groups.querySelectorAll("[data-draw]:not([data-ready])").forEach(prepare);
        showKeys(groups);
        if (groups.children.length === 0) {
            // In Review the next series follow; in Add you can add more photos.
            sessionStorage.setItem("messages", JSON.stringify(answer.messages));
            location.href = groups.dataset.next;
            return;
        }
        setActive(groups.children[Math.min(index, groups.children.length - 1)], true);
    } catch {
        toast([["error", tr("Saving failed. Restart the app.")]]);
    } finally {
        delete group.dataset.busy;
        group.classList.remove("busy");
    }
});

function prepare(button) {
    button.dataset.ready = "1";
    setupDrawing(button);
}
for (const button of groups.querySelectorAll("[data-draw]")) button.dataset.ready = "1";

for (const type of ["pointerdown", "focusin"]) {
    groups.addEventListener(type, (event) => setActive(event.target.closest(".group") ?? active));
}

for (const type of ["pointermove", "wheel"]) {
    document.addEventListener(type, () => (mouseMoved = true), { passive: true });
}

/** Opens or closes the box on the photo under the mouse, otherwise on the one that is open or the large one. */
function toggleBox() {
    // Opening a box moves the photos. Without moving the mouse, the same key closes that box again.
    const under = groups.querySelector(".pick:hover");
    const same = !mouseMoved && active.contains(lastDrawn) ? lastDrawn : null;
    const pointed = mouseMoved || active.contains(under) ? under : null;
    const photo = same || pointed || active.querySelector(".pick.drawing") || active.querySelector(".pick");
    setActive(photo.closest(".group"));
    for (const open of active.querySelectorAll(".pick.drawing")) {
        if (open !== photo) open.querySelector("[data-draw]").click();
    }
    photo.querySelector("[data-draw]")?.click();
    [mouseMoved, lastDrawn] = [false, photo];
}

document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && event.target.name === "species") return event.target.blur();
    if (event.defaultPrevented || event.repeat || !active || busyTyping(event)) return;
    const name = Object.keys(shortcuts).find((action) => shortcuts[action] === pressed(event));
    const press = (selector) => active.querySelector(selector)?.click();
    const actions = {
        next: () => step(1),
        previous: () => step(-1),
        skip: () => press('[name="skip"]'),
        box: toggleBox,
        best: () => press("[data-best]"),
        all: () => press("[data-flip-all]"),
        other: () => active.querySelector('[name="species"]').focus(),
    };
    const choice = /^choose(\d)$/.exec(name ?? "")?.[1];
    if (choice) actions[name] = () => active.querySelectorAll(".choice")[choice - 1]?.click();
    if (!actions[name]) return;
    event.preventDefault();
    actions[name]();
});

// After undo, or back from another page: to the series with that photo.
const wanted = groups.dataset.wanted && groups.querySelector(`.select[value="${groups.dataset.wanted}"]`);
setActive(wanted ? wanted.closest(".group") : groups.firstElementChild, Boolean(wanted));
// In a long series the photo itself can be further down.
if (wanted) wanted.closest("li").scrollIntoView({ block: "nearest" });
// The browser can put back the page as it was, with photos that have a bird by now.
addEventListener("pageshow", (event) => event.persisted && location.reload());

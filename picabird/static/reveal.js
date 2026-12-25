// Right-click on a photo of a trip: show it in Finder or Explorer.
document.addEventListener("contextmenu", (event) => {
    document.getElementById("menu")?.remove();
    const photo = event.target.closest?.(".photos > li")?.querySelector("[data-reveal]") ?? event.target.closest?.("[data-reveal]");
    if (!photo?.dataset.reveal) return;
    event.preventDefault();
    const { reveal, revealLabel } = photo.dataset;
    const item = make("button", { type: "button", className: "button plain" }, revealLabel);
    const menu = make("div", { id: "menu" }, item);
    item.addEventListener("click", async (click) => {
        click.stopPropagation();
        menu.remove();
        const { problem } = await fetch(reveal, { method: "POST" })
            .then((response) => response.json())
            .catch(() => ({ problem: tr("The app is not responding.") }));
        if (problem) toast([["error", problem]]);
    });
    // An open photo is above the page, so the menu must be inside it.
    (document.querySelector("dialog[open]") ?? document.body).append(menu);
    const { width, height } = menu.getBoundingClientRect();
    Object.assign(menu.style, { left: `${Math.min(event.clientX, innerWidth - width - 8)}px`, top: `${Math.min(event.clientY, innerHeight - height - 8)}px` });
});
for (const type of ["pointerdown", "wheel", "keydown", "blur"]) {
    addEventListener(type, (event) => {
        const menu = document.getElementById("menu");
        // "blur" also comes from a button on the page; only that of the window counts.
        if (!menu || (type === "blur" ? event.target !== window : menu.contains(event.target))) return;
        menu.remove();
        if (event.key !== "Escape") return;
        // Escape only closes the menu, not the photo below it.
        event.preventDefault();
        event.stopPropagation();
    }, { capture: true, passive: type === "wheel" });
}

// As long as the photos of a trip are being looked at, groups are added.
const reading = document.getElementById("reading");
if (reading) {
    const timer = setInterval(async () => {
        const state = await fetch(reading.dataset.url).then((response) => response.json()).catch(() => null);
        if (!state) return;
        reading.querySelector("progress").value = state.done;
        if (state.running) return;
        clearInterval(timer);
        // If you are already choosing, the page refreshes after your next choice.
        if (document.querySelector("[data-touched], dialog[open]")) reading.remove();
        else location.reload();
    }, 1500);
}

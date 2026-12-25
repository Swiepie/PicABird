// Another bird for one photo, on every page: with the key for the photo under the mouse, or with a button.
document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-bird]");
    if (button) askBird(photoIn(button.closest("li")), birdChosen);
});

document.addEventListener("keydown", (event) => {
    if (event.repeat || busyTyping(event) || pressed(event) !== shortcuts.species) return;
    const photo = photoIn(document.querySelector(".photos > li:hover")) ?? photoIn(document.activeElement.closest(".photos > li"));
    if (!photo) return;
    event.preventDefault();
    askBird(photo, birdChosen);
});

/** The photo in this place of a list, if it is on your computer. The heart knows which one it is. */
function photoIn(item) {
    const key = item?.querySelector('.heart[data-heart^="p"]')?.dataset.heart;
    return key && { key, small: item.querySelector("img")?.src };
}

/** Asks which bird is in the photo and saves it. `onChosen` receives the photo and the name. */
function askBird(photo, onChosen) {
    const input = make("input", { autocomplete: "off" });
    input.setAttribute("list", "species-names");
    input.setAttribute("aria-label", tr("Another bird"));
    const problem = make("p", { className: "message error", hidden: true });
    problem.setAttribute("role", "status");
    const cancel = make("button", { type: "button", className: "button plain" }, tr("Cancel"));
    const choose = make("button", { className: "button" }, tr("Choose"));
    const form = make("form", {}, make("h2", {}, tr("Another bird")), ...(photo.small ? [make("img", { src: photo.small, alt: "" })] : []),
        input, problem, make("div", { className: "row" }, cancel, choose));
    const dialog = make("dialog", { className: "ask bird" }, form);
    dialog.setAttribute("aria-label", tr("Another bird"));
    cancel.addEventListener("click", () => dialog.close());
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (choose.disabled) return;
        choose.disabled = true;
        const body = new URLSearchParams({ species: input.value });
        // Just added? Then the tick for good photos applies here too.
        if (document.querySelector('.group [name="good"]:checked')) body.set("good", "1");
        const answer = await fetch(`${document.body.dataset.infoUrl}${photo.key.slice(1)}/bird`, { method: "POST", body })
            .then((response) => (response.ok ? response.json() : Promise.reject()))
            .catch(() => ({ problem: tr("Saving failed. Restart the app.") }));
        choose.disabled = false;
        if (answer.problem) {
            problem.textContent = answer.problem;
            problem.hidden = false;
            input.select();
            return;
        }
        dialog.close();
        onChosen(photo, answer.name);
    });
    dialog.addEventListener("close", () => dialog.remove());
    // The large photo behind it must not react too.
    dialog.addEventListener("keydown", (event) => event.stopPropagation());
    (document.fullscreenElement ?? document.body).append(dialog);
    dialog.showModal();
    input.focus();
}

/** Shows the page again with the new bird, in the same place. In Review that is the rest of the series. */
function birdChosen(photo) {
    sessionStorage.setItem("back", "1");
    if (location.pathname === "/review") location.href = `/review?photo=${photo.key.slice(1)}`;
    else location.reload();
}

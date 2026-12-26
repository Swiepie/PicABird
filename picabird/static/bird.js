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
    return key && { key };
}

/** Asks which bird is in the photo and saves it. `onChosen` receives the photo and the name. */
function askBird(photo, onChosen) {
    const url = `${document.body.dataset.infoUrl}${photo.key.slice(1)}/bird`;
    const crop = make("div", { className: "crop" }, make("img", { src: `/image/${photo.key.slice(1)}?large=1`, alt: "", draggable: false }));
    const whole = make("button", { type: "button", className: "link", hidden: true }, tr("Use whole photo"));
    const hint = make("p", { className: "muted", hidden: true }, `${tr("Draw a box around the bird. The suggestions update with it.")} `, whole);
    const result = make("div", {}, make("p", { className: "muted" }, tr("Looking…")));
    result.setAttribute("aria-live", "polite");
    const input = make("input", { name: "species", autocomplete: "off" });
    input.setAttribute("list", "species-names");
    const problem = make("p", { className: "message error", hidden: true });
    problem.setAttribute("role", "status");
    const cancel = make("button", { type: "button", className: "button plain" }, tr("Cancel"));
    const choose = make("button", { className: "button" }, tr("Choose"));
    const form = make("form", {}, make("div", { className: "stage-crop" }, crop, hint),
        make("div", {}, make("h2", {}, tr("Which bird is it?")), result,
            make("div", { className: "row" }, make("label", {}, `${tr("Another bird")} `, input), choose), problem, cancel));
    const dialog = make("dialog", { className: "ask bird" }, form);
    dialog.setAttribute("aria-label", tr("Another bird"));

    // With recognition you can draw a box, and it then only looks there.
    const setupBox = ({ area, look, seen, html }) => {
        result.innerHTML = html;
        if (!look) return;
        const find = (next) => {
            whole.hidden = !next;
            void recogniseBox(look, next, result);
        };
        const picker = boxPicker(crop, area, find);
        whole.addEventListener("click", () => picker.clear());
        hint.hidden = false;
        whole.hidden = !area;
        if (!seen) find(area);
    };
    fetch(url).then((response) => (response.ok ? response.json() : Promise.reject())).then(setupBox).catch(() => result.replaceChildren());

    // For a bird that is not in the list yet: the same choice again, but now it is added.
    const add = make("button", { type: "button", className: "link" }, tr("Add as a new species"));
    add.addEventListener("click", () => {
        const extra = make("input", { type: "hidden", name: "add_species", value: "1" });
        form.append(extra);
        form.requestSubmit(choose);
        extra.remove();
    });

    let saving = false;
    cancel.addEventListener("click", () => dialog.close());
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (saving) return;
        saving = true;
        const body = new URLSearchParams(new FormData(form, event.submitter));
        // Just added? Then the tick for good photos applies here too.
        if (document.querySelector('.group [name="good"]:checked')) body.set("good", "1");
        const answer = await fetch(url, { method: "POST", body })
            .then((response) => (response.ok ? response.json() : Promise.reject()))
            .catch(() => ({ problem: tr("Saving failed. Restart the app.") }));
        saving = false;
        if (answer.problem) {
            problem.replaceChildren(answer.problem, ...(answer.unknown ? [" ", add] : []));
            problem.hidden = false;
            input.select();
            return;
        }
        dialog.close();
        onChosen(photo, answer.name);
    });
    dialog.addEventListener("close", () => dialog.remove());
    dialog.addEventListener("keydown", (event) => {
        // Enter chooses the typed bird, not the first suggestion.
        if (event.key === "Enter" && event.target === input) {
            event.preventDefault();
            form.requestSubmit(choose);
        }
        closeOnEscape(event, dialog);
        // The large photo behind it must not react too.
        event.stopPropagation();
    });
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

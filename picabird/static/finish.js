// A trip: once every photo has a choice, the app asks whether you are done. After "Not yet" it does not ask again until there
// is something new to choose; the button at the top is always there.
const finish = document.getElementById("finish");
const { trip, left, kept, rejected, allUrl } = finish.dataset;
const asked = `not-finished:${trip}`;
if (Number(left)) localStorage.removeItem(asked);
else if (Number(kept) && !localStorage.getItem(asked)) askToFinish();

function askToFinish() {
    const later = make("button", { type: "button", className: "button plain" }, tr("Not yet"));
    const done = make("button", { type: "button", className: "button" }, tr("Finish trip"));
    const dialog = make("dialog", { className: "ask" }, make("h2", {}, tr("Are you done with this trip?")),
        make("p", {}, tr("{kept} kept, {rest} rejected.", { kept, rest: rejected })),
        make("p", {}, `${tr("The photos you kept become an album")}.`), make("div", { className: "row" }, later, done));
    later.addEventListener("click", () => dialog.close());
    done.addEventListener("click", () => {
        later.disabled = done.disabled = true;
        localStorage.setItem(asked, "1"); // also when you open the trip again
        finish.requestSubmit();
    });
    dialog.addEventListener("cancel", (event) => done.disabled && event.preventDefault());
    // Then you see all photos of the trip, with what you chose.
    dialog.addEventListener("close", () => {
        dialog.remove();
        localStorage.setItem(asked, "1");
        if (location.pathname + location.search !== allUrl) location.replace(allUrl);
    });
    dialog.addEventListener("keydown", (event) => {
        closeOnEscape(event, dialog);
        event.stopPropagation();
    });
    document.body.append(dialog);
    dialog.showModal();
    done.focus();
}

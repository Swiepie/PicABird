// The place of one photo ([data-place]) or of all chosen photos ([data-place-chosen]). The window with the map
// is only loaded when you ask for it.
document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-place], [data-place-chosen]");
    if (button) void askPlace(button.dataset.place ? [button.dataset.place] : chosenKeys(button));
});

/** In a trip the photos are called "photo" too; there data-place-chosen is "t". */
const chosenKeys = (button) =>
    chosenBoxes().map((box) => ({ photo: button.dataset.placeChosen || "p", online: "o", trip: "t" })[box.name] + box.value);

let mapStyle = null;
let askingPlace = false;
async function askPlace(keys) {
    if (askingPlace) return;
    askingPlace = true;
    try {
        const { placeUrl, placeScript, placeStyle } = document.body.dataset;
        mapStyle ??= document.querySelector(`link[href="${placeStyle}"]`) ? Promise.resolve() : new Promise((resolve, reject) => {
            const link = make("link", { rel: "stylesheet", href: placeStyle, onload: resolve, onerror: reject });
            // Before the styles that change it.
            document.querySelector('link[href*="/controls.css"]').after(link);
        });
        const [{ choosePlace }] = await Promise.all([import(placeScript), mapStyle]);
        await choosePlace(placeUrl, keys, placeChosen);
    } catch {
        mapStyle = null;
        toast([["error", tr("That failed. Try again.")]]);
    } finally {
        askingPlace = false;
    }
}

/** From the large photo you stay there; otherwise the page shows itself again, with what you had chosen. */
function placeChosen(messages) {
    if (document.querySelector("dialog.viewer[open]")) {
        document.dispatchEvent(new Event("placed"));
        return toast(messages);
    }
    sessionStorage.setItem("messages", JSON.stringify(messages));
    sessionStorage.setItem("back", "1");
    location.reload();
}

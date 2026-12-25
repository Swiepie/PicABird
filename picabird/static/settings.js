// Settings: every change is saved, and the server returns the new CSS.
const looksForm = document.getElementById("looks");
const looksInputs = [...looksForm.querySelectorAll("[data-group]")];
const colourInputs = looksInputs.filter((input) => input.type === "color");
let saving = false;
let changed = false;

async function save() {
    // Dragging in a colour picker gives many changes: one request at a time, always with the latest state.
    changed = true;
    if (saving) return;
    saving = true;
    const status = document.getElementById("looks-status");
    try {
        while (changed) {
            changed = false;
            const data = { scheme: looksForm.dataset.scheme, own: { light: {}, dark: {} }, sizes: {}, weights: {} };
            for (const { dataset, type, value } of looksInputs) {
                if (type === "range") data[dataset.group][dataset.name] = Number(value);
                // A colour you did not choose yourself keeps following the others.
                else if (dataset.own) data.own[dataset.group][dataset.name] = value;
            }
            const response = await fetch(looksForm.dataset.url, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(data),
            });
            if (!response.ok) throw new Error(response.status);
            const { css, warnings, example, shown } = await response.json();
            document.getElementById("own-looks").textContent = css;
            document.dispatchEvent(new Event("looks"));
            for (const input of colourInputs) {
                if (!input.dataset.own) input.value = shown[input.dataset.group][input.dataset.name];
            }
            if (example) document.getElementById("example").innerHTML = example;
            for (const line of looksForm.querySelectorAll("[data-warning]")) {
                line.textContent = warnings[line.dataset.warning];
                line.hidden = !line.textContent;
            }
        }
        status.textContent = tr("Saved.");
    } catch {
        status.textContent = tr("Saving failed. Restart the app.");
    } finally {
        saving = false;
    }
}

function show(input) {
    const usual = input.closest("li").querySelector(".link");
    if (input.type === "color") {
        usual.hidden = !input.dataset.own;
        const { group } = input.dataset;
        looksForm.querySelector(`[data-original="${group}"]`).hidden =
            !colourInputs.some(({ dataset }) => dataset.own && dataset.group === group);
        return;
    }
    usual.hidden = usual.dataset.value === input.value;
    input.closest("li").querySelector("output").textContent = `${input.value}%`;
}

function chosen(input) {
    if (input.type === "color") input.dataset.own = "1";
    show(input);
}

function usualColours(inputs) {
    for (const input of inputs) {
        delete input.dataset.own;
        show(input);
    }
    save();
}

for (const input of looksInputs) {
    // Only adjust the text on release, otherwise the slider jumps under your mouse.
    input.addEventListener("input", () => {
        chosen(input);
        if (input.type === "color") save();
    });
    input.addEventListener("change", save);
}

for (const button of looksForm.querySelectorAll("[data-for]")) {
    button.addEventListener("click", () => {
        const input = document.getElementById(button.dataset.for);
        input.value = button.dataset.value;
        chosen(input);
        save();
    });
}
for (const button of looksForm.querySelectorAll("[data-usual]:not([data-reset-key])")) {
    button.addEventListener("click", () => usualColours([document.getElementById(button.dataset.usual)]));
}
for (const button of looksForm.querySelectorAll("[data-original]")) {
    button.addEventListener("click", () =>
        usualColours(colourInputs.filter(({ dataset }) => dataset.group === button.dataset.original)));
}
looksForm.addEventListener("submit", (event) => event.preventDefault());

document.getElementById("style").addEventListener("submit", (event) => {
    const button = event.submitter;
    // Deleting asks for a second click.
    if (button?.dataset.sure && button.textContent !== button.dataset.sure) {
        event.preventDefault();
        const usual = button.textContent;
        button.textContent = button.dataset.sure;
        button.addEventListener("blur", () => (button.textContent = usual), { once: true });
        return;
    }
    // Save your last colour first, because it belongs with it.
    if (!saving) return;
    event.preventDefault();
    setTimeout(() => event.target.requestSubmit(button), 50);
});

// Keys: click a key, and the next one you press becomes the new one.
const keyList = document.querySelector("#keys .settings");
const keyStatus = document.getElementById("key-status");
let recording = null;

async function saveKeys(name, key) {
    const taken = Object.keys(shortcuts).find((other) => other !== name && shortcuts[other] === key);
    keyStatus.hidden = !taken;
    if (taken) {
        const label = keyList.querySelector(`[data-set-key="${taken}"]`).closest("li").querySelector(".name").textContent;
        keyStatus.textContent = tr("{key} is already used for: {action}.", { key: keyLabel(key), action: label.toLowerCase() });
        return;
    }
    const response = await fetch(keyList.dataset.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...shortcuts, [name]: key }),
    });
    Object.assign(shortcuts, (await response.json()).keys);
    const reset = keyList.querySelector(`[data-reset-key="${name}"]`);
    reset.hidden = reset.dataset.usual === shortcuts[name];
}

function stopRecording() {
    recording?.classList.remove("recording");
    recording = null;
    showKeys(keyList);
}

keyList.addEventListener("click", (event) => {
    const set = event.target.closest("[data-set-key]");
    const reset = event.target.closest("[data-reset-key]");
    stopRecording();
    if (reset) saveKeys(reset.dataset.resetKey, reset.dataset.usual).then(() => showKeys(keyList));
    if (!set) return;
    recording = set;
    set.classList.add("recording");
    set.querySelector("[data-key]").textContent = tr("Press a key");
});

// Here first, so that Ctrl+Z does not undo anything while choosing.
window.addEventListener("keydown", async (event) => {
    if (!recording) return;
    if (event.key === "Tab") return stopRecording();
    event.preventDefault();
    event.stopPropagation();
    // Escape stops choosing, except where it is a key you can choose.
    if (event.key === "Escape" && recording.dataset.setKey !== "back") return stopRecording();
    const key = pressed(event);
    // Enter and space already operate the buttons themselves.
    if (!key || ["Enter", " "].includes(event.key)) return;
    await saveKeys(recording.dataset.setKey, key);
    stopRecording();
}, true);

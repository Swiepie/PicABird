// Dropping in or choosing photos: with one photo you point out the bird, several photos are judged together.
// Next to photos you added before, the new ones join them.
const drop = document.getElementById("drop");
const input = drop.querySelector("input");
const status = document.getElementById("drop-status");

/** The photos already on this page, and which of them you unticked. */
function present() {
    const one = document.querySelector("[data-photo]");
    if (one) return { ids: [one.dataset.photo], off: [] };
    const boxes = [...document.querySelectorAll("#groups .select")];
    return { ids: boxes.map((box) => box.value), off: boxes.filter((box) => !box.checked).map((box) => box.value) };
}

async function sendOne(file, together) {
    const body = new FormData();
    body.append("photo", file);
    if (together) body.append("together", "1");
    const response = await fetch(drop.getAttribute("action"), { method: "POST", body });
    return response.json();
}

async function send(files) {
    if (files.length === 0) {
        status.textContent = tr("That is not a file. Drag the photos from a folder.");
        return;
    }
    const all = [...files];
    const { ids, off } = present();
    const together = ids.length + all.length > 1;
    const added = [];
    const problems = [];
    try {
        for (const [index, file] of all.entries()) {
            status.textContent = all.length === 1 ? tr("Adding…") : tr("Photo {number} of {total}…", { number: index + 1, total: all.length });
            const answer = await sendOne(file, together);
            if (answer.error) problems.push(answer.error);
            else added.push(answer);
        }
        const query = new URLSearchParams([...ids, ...added.map(({ id }) => id)].map((id) => ["photo", id]));
        for (const id of off) query.append("off", id);
        const several = ids.length + added.length > 1;
        const next = added.length === 0 ? null : several ? `${drop.dataset.together}?${query}` : added[0].url;
        status.textContent = problems.join(" ");
        // If you should read what went wrong first, you go on yourself.
        if (next && problems.length === 0) location.href = next;
        else if (next) {
            const link = document.createElement("a");
            Object.assign(link, { href: next, textContent: tr("Continue with the other photos") });
            status.append(" ", link);
        }
    } catch {
        status.textContent = tr("Adding failed.");
    }
    input.value = "";
}

input.addEventListener("change", () => input.files.length && send(input.files));
// You may drop anywhere on the page.
document.addEventListener("dragover", () => drop.classList.add("over"));
document.addEventListener("dragleave", (event) => event.relatedTarget || drop.classList.remove("over"));
document.addEventListener("drop", (event) => {
    drop.classList.remove("over");
    send(event.dataTransfer.files);
});

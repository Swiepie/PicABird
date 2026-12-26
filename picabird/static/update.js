// Settings, Version: looking for a new version, and installing it.
{
    const section = document.getElementById("version");
    const status = document.getElementById("version-status");
    const bar = document.getElementById("version-bar");
    const find = document.getElementById("find-version");
    const install = document.getElementById("install-version");
    const found = document.getElementById("new-version");

    const post = async (url) => (await fetch(url, { method: "POST" })).json();

    function stop(text) {
        status.textContent = text;
        bar.hidden = true;
        find.disabled = install.disabled = false;
    }

    async function search() {
        find.disabled = true;
        found.hidden = true;
        status.textContent = tr("Checking…");
        try {
            const { problem, version, news } = await post(section.dataset.findUrl);
            if (version) {
                found.querySelector(".name").textContent = tr("Version {number} is available", { number: version });
                // Every line of the release on GitHub is one thing that is new.
                found.querySelector("ul").replaceChildren(...news.split("\n").filter((line) => line.trim())
                    .map((line) => make("li", {}, line.replace(/^\s*[-*] /, ""))));
                found.hidden = false;
            }
            stop(problem ?? (version ? "" : tr("You have the latest version.")));
        } catch {
            stop(tr("Checking failed. Try again."));
        }
    }

    async function follow() {
        let state;
        try {
            state = await (await fetch(section.dataset.stateUrl)).json();
        } catch {
            stop(tr("The new version will open by itself."));
            find.disabled = install.disabled = true;
            return;
        }
        if (!state.running) return stop(state.message);
        if (state.total) {
            bar.max = state.total;
            bar.value = state.done;
        }
        status.textContent = state.total && state.done >= state.total
            ? tr("The app will close and reopen in the new version. This takes a moment.")
            : tr("The new version is being downloaded. The app then closes briefly and reopens by itself.");
        setTimeout(follow, 700);
    }

    find.addEventListener("click", search);
    install.addEventListener("click", async () => {
        find.disabled = install.disabled = true;
        try {
            const { problem } = await post(section.dataset.installUrl);
            if (problem) return stop(problem);
            bar.removeAttribute("value");
            bar.hidden = false;
            follow();
        } catch {
            stop(tr("Updating failed. Try again."));
        }
    });
}

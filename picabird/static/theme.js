/** How many photos are in a row; `kind` is "species", "photos" or "review". Here, so the page is right at once. */
function photosPerRow(kind, count) {
    try {
        if (count) localStorage.setItem(`per-row-${kind}`, count);
        else count = Number(localStorage.getItem(`per-row-${kind}`));
    } catch {
        // Without storage the choice only applies to this page.
    }
    if (!count) return;
    document.documentElement.dataset[`per${kind}`] = "";
    document.documentElement.style.setProperty(`--per-${kind}`, count);
}
photosPerRow("species");
photosPerRow("photos");
photosPerRow("review");

// The fade between two pages (base.css) draws them once more. With this many photos, or when
// those are still on the way, that takes longer than it is worth.
for (const type of ["pageswap", "pagereveal"]) {
    addEventListener(type, ({ viewTransition }) => {
        viewTransition?.ready.catch(() => {}); // also when you already click on
        if (document.querySelector(".loading, #photos > li:nth-child(10000)")) viewTransition?.skipTransition();
    });
}

/**
 * Light or dark. Without a choice of your own the site follows your device. This script
 * is in the <head>, so the page does not flash white first.
 */
(() => {
    const KEY = "theme";
    const COLORS = { light: "#f5f5f7", dark: "#161617" };
    const device = window.matchMedia("(prefers-color-scheme: dark)");
    const stored = () => {
        try {
            return localStorage.getItem(KEY);
        } catch {
            return null;
        }
    };
    let choice = stored();

    const current = () =>
        choice === "light" || choice === "dark" ? choice : device.matches ? "dark" : "light";

    const apply = () => {
        const theme = current();
        document.documentElement.dataset.theme = theme;
        document.querySelector('meta[name="theme-color"]')?.setAttribute("content", COLORS[theme]);
        colourWindow();
        // The choice on the Settings page.
        for (const button of document.querySelectorAll("[data-theme-choice]")) {
            button.setAttribute("aria-pressed", String(button.dataset.themeChoice === (choice ?? "")));
        }
    };

    // Windows draws the title bar itself, and behind the page is the window; we only pass on the colours.
    let told = "";
    const colourWindow = () => {
        if (!document.documentElement.dataset.window) return;
        const style = getComputedStyle(document.documentElement);
        const [colour, background] = ["--sidebar", "--background"].map((name) => style.getPropertyValue(name).trim());
        const text = `${colour} ${background} ${current()}`;
        if (text === told) return;
        told = text;
        fetch("/settings/window", { method: "POST", body: new URLSearchParams({ colour, background, dark: current() === "dark" ? "1" : "" }) })
            .then((response) => { if (!response.ok) told = ""; }, () => { told = ""; });
    };
    // Another colour in Settings.
    document.addEventListener("looks", colourWindow);

    // If the window fills the whole screen, the buttons of the Mac are gone and the strip is not needed.
    if (document.documentElement.dataset.window === "mac") {
        const fit = () => document.documentElement.style.setProperty("--bar", innerHeight >= screen.height ? "0px" : "");
        fit();
        window.addEventListener("resize", fit);
    }

    const choose = (next) => {
        choice = next;
        try {
            if (choice) localStorage.setItem(KEY, choice);
            else localStorage.removeItem(KEY);
        } catch {
            // Without storage the choice only applies to this page.
        }
        apply();
    };

    apply();
    device.addEventListener("change", apply);
    // Also after "back" and with a choice in another tab.
    const reload = () => {
        choice = stored();
        apply();
    };
    window.addEventListener("pageshow", reload);
    window.addEventListener("storage", reload);
    document.addEventListener("DOMContentLoaded", () => {
        for (const option of document.querySelectorAll("[data-theme-choice]")) {
            option.addEventListener("click", () => {
                pick(option); // in app.js
                choose(option.dataset.themeChoice || null);
            });
        }
        apply();
    });
})();

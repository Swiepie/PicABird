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

    // On Windows the title bar is not part of the page, and behind the page is the window.
    // We pass on the colours, and how far the sidebar goes. Under a question everything is darker.
    let told = "";
    let busy = false;
    const colourWindow = () => {
        const menu = document.querySelector(".sidebar");
        if (!document.documentElement.dataset.window || !menu) return;
        const style = getComputedStyle(document.documentElement);
        const shade = document.querySelector(".ask:modal") ? 0.65 : 1;
        const [sidebar, background] = ["--sidebar", "--background"].map((name) =>
            style.getPropertyValue(name).trim().replace(/[0-9a-f]{2}/gi, (part) => Math.round(parseInt(part, 16) * shade).toString(16).padStart(2, "0")));
        const width = document.querySelector(".viewer:modal") ? 0 : Math.round(menu.getBoundingClientRect().width * devicePixelRatio);
        const text = new URLSearchParams({ sidebar, background, width, dark: current() === "dark" ? "1" : "",
            follows: choice === "light" || choice === "dark" ? "" : "1" });
        if (busy || String(text) === told) return;
        told = String(text);
        try {
            // For the opening screen, which is there before your own colours are.
            if (shade === 1) localStorage.setItem(`opening-${current()}`, `${background} ${style.getPropertyValue("--text").trim()}`);
        } catch {
            // Then it has the standard colours.
        }
        // One at a time, so the last one also arrives last.
        busy = true;
        fetch("/settings/window", { method: "POST", body: text })
            .then((response) => response.ok, () => false)
            .then((good) => {
                busy = false;
                if (good) colourWindow();
                else told = "";
            });
    };
    // Another colour in Settings.
    document.addEventListener("looks", colourWindow);
    if (document.documentElement.dataset.window === "windows") {
        window.addEventListener("resize", colourWindow);
        // A large photo or a question opens or closes.
        document.addEventListener("DOMContentLoaded", () => {
            new MutationObserver(() => requestAnimationFrame(colourWindow)).observe(document.body, { childList: true });
        });
    }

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

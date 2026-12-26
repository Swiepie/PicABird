// How many photos are in a row: with the slider, by pinching, or with Ctrl and the mouse wheel.
// theme.js already sets the choice itself before the page is drawn.
// In Review every series has a grid of its own, and they come and go. They are all the same size.
const GRIDS = "#groups .photos, .photos:not(.strip, .big, .sure)";
const photoGrid = document.querySelector(GRIDS);
const FEWEST = 2;

function setupSizes(list) {
    const series = document.getElementById("groups");
    const kind = series ? "review" : list.classList.contains("cards") ? "species" : "photos";
    const slider = document.getElementById("per-row");
    const smallest = 7 * parseFloat(getComputedStyle(document.documentElement).fontSize);
    const gap = () => parseFloat(getComputedStyle(list).columnGap);
    const most = () => Math.max(FEWEST, Math.floor((list.clientWidth + gap()) / (smallest + gap())));
    const now = () => getComputedStyle(list).gridTemplateColumns.split(" ").length;
    const limit = (count) => Math.min(most(), Math.max(FEWEST, count));

    // The slider goes from many small to few large.
    const show = () => {
        if (!slider || !list.clientWidth) return;
        slider.min = -most();
        slider.max = -FEWEST;
        slider.value = -now();
        slider.title = tr("{count} per row", { count: now() });
        slider.setAttribute("aria-valuetext", slider.title);
    };
    const set = (count, anchor) => {
        const wanted = limit(count);
        if (wanted === now()) return;
        const before = anchor?.getBoundingClientRect().top;
        photosPerRow(kind, wanted);
        sharpen();
        // What is under your fingers stays in view.
        if (anchor) scrollBy(0, anchor.getBoundingClientRect().top - before);
        show();
    };

    slider?.addEventListener("input", () => set(-slider.value));
    for (const button of document.querySelectorAll("[data-per-row]")) {
        button.addEventListener("click", () => set(now() + Number(button.dataset.perRow)));
    }

    // The small images are 640 pixels wide. If the photos are larger, the app fetches a sharper image.
    const sharpen = () => {
        if (!list.clientWidth || (list.clientWidth / now()) * devicePixelRatio < 800) return;
        for (const image of document.querySelectorAll('.photos:not(.strip, .big, .sure) img[src*="/image/"]:not([src*="?"])')) image.src += "?medium=1";
    };
    new ResizeObserver(() => {
        show();
        sharpen();
    }).observe(series ?? list);
    new MutationObserver(() => {
        list = document.querySelector(GRIDS) ?? list;
        sharpen();
    }).observe(series ?? list, { childList: true, subtree: true });

    let exact = 0;
    let anchor = null;
    const begin = ({ clientX, clientY }) => {
        exact = now();
        anchor = scrollY > 0 ? document.elementFromPoint(clientX, clientY)?.closest(".photos > li") : null;
    };
    const busy = () => document.querySelector("dialog[open]");

    // Windows sends pinching as scrolling with Ctrl, a Mac as a gesture.
    let pause;
    document.addEventListener("wheel", (event) => {
        if (!event.ctrlKey || busy()) return;
        event.preventDefault();
        if (!pause) begin(event);
        clearTimeout(pause);
        pause = setTimeout(() => (pause = 0), 300);
        const step = Math.max(-25, Math.min(25, event.deltaY));
        exact = limit(exact * Math.exp(step / 100));
        set(Math.round(exact), anchor);
    }, { passive: false });
    let start = 0;
    document.addEventListener("gesturestart", (event) => {
        if (busy()) return;
        event.preventDefault();
        begin(event);
        start = exact;
    });
    document.addEventListener("gesturechange", (event) => {
        if (busy() || !start) return;
        event.preventDefault();
        set(Math.round(start / event.scale), anchor);
    });
}
if (photoGrid) setupSizes(photoGrid);

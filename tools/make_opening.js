// Films the bird of picabird/screen/page.html for the opening screen on Windows (picabird/bird.py):
// `node tools/make_opening.js folder` saves every picture, and tools/make_opening.py puts them together. Needs Playwright.
const { chromium } = require("playwright");
const { mkdirSync } = require("fs");
const { join, resolve } = require("path");

const PAGE = resolve(__dirname, "../picabird/screen/page.html");
const PER_SECOND = 60;
const PARTS = { landing: [0, 1200], sitting: [1200, 4800] }; // milliseconds, as in the page itself

(async () => {
    const browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 600, height: 600 }, deviceScaleFactor: 2 });
    await page.route("**/opening", () => {}); // never ready
    await page.route("http://bird/", (route) => route.fulfill({ path: PAGE, contentType: "text/html" }));
    await page.goto("http://bird/");
    await page.addStyleTag({ content: "body { background: none !important; }" });
    for (const [part, [from, to]] of Object.entries(PARTS)) {
        mkdirSync(join(process.argv[2], part), { recursive: true });
        for (let i = 0; i < ((to - from) * PER_SECOND) / 1000; i++) {
            await page.evaluate((time) => {
                for (const animation of document.getAnimations()) {
                    animation.pause();
                    animation.currentTime = time;
                }
            }, from + (i * 1000) / PER_SECOND);
            await page.locator("svg").screenshot({ path: join(process.argv[2], part, `${String(i).padStart(4, "0")}.png`), omitBackground: true });
        }
    }
    await browser.close();
})();

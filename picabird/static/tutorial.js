// The tutorial: a card next to the part of the page it is about. It starts by itself in an empty app, and again from Settings.
// The step is in sessionStorage, because the tutorial goes over several pages.
(() => {
    const PRACTICE = "/tutorial";
    const KEY = "tutorial";
    const MARGIN = 12;
    const practice = [...document.querySelectorAll("[data-practice]")];
    const [first, second] = practice;

    /**
     * `target`: the part that stays light. With `act` that part works, and the step goes on once you have done it;
     * otherwise there is a Next button. The card stays off `view`, and with `below` it goes under the target if it can. `act` gets the function that goes on.
     */
    const STEPS = [
        {
            title: () => tr("Welcome to PicABird"),
            text: () => [tr("Shall we go through the app together? It is short, and you practise with drawn photos, so nothing happens to your own.")],
            extra: languages,
            next: () => tr("Start"),
        },
        {
            page: PRACTICE,
            target: () => first.querySelector("li:last-child .tick"),
            view: () => first.querySelector("li:last-child"),
            title: () => tr("One photo does not belong"),
            text: () => [tr("In Review, photos taken shortly after each other are together. This time a different bird landed on the branch: untick that photo.")],
            act: (go) => first.querySelector("li:last-child .select").addEventListener("change", go, { once: true }),
        },
        {
            page: PRACTICE,
            target: () => first.querySelector(".choices"),
            below: true,
            title: () => tr("Which bird is it?"),
            text: () => [tr("The app suggests birds, but you decide. Click the bird that is in the two photos you kept.")],
            hint: () => tr("Not that one. Look at the blue back and the long bill."),
            act: (go) => choose(first, go),
        },
        {
            page: PRACTICE,
            target: () => second.querySelector(".choices"),
            below: true,
            title: () => tr("Now with the keyboard"),
            text: () => [tr("The photo you unticked is still here. Press {key} for the first suggestion, or click it.", { key: keyLabel(shortcuts.choose1) })],
            hint: () => tr("Not that one. Look at the orange face and the brown back."),
            act: (go) => choose(second, go),
        },
        {
            page: PRACTICE,
            title: () => tr("Well done!"),
            text: () => [
                tr("That is how you give all your photos a bird."),
                tr("Made a mistake? {key} undoes your last choice, and you can go back up to a hundred choices.", { key: keyLabel(shortcuts.undo) }),
            ],
        },
        {
            page: PRACTICE,
            target: () => document.querySelector(".sidebar nav"),
            title: () => tr("Your birds"),
            text: () => [tr("Here you find everything that has a bird: per species, all photos together, your favourites under Hearts, and your sightings on the map.")],
        },
        {
            page: PRACTICE,
            target: () => document.querySelectorAll(".sidebar nav")[1],
            title: () => tr("Your photos"),
            text: () => [
                tr("Clean up shows nearly identical photos together, so you keep the best one. Trips sorts photos straight from your camera."),
                tr("With Add you drop in a single photo and get suggestions right away."),
            ],
            back: true,
        },
        {
            page: PRACTICE,
            target: () => document.querySelector('.sidebar a[href="/data"]'),
            title: () => tr("Now your own photos"),
            text: () => [tr("Everything starts in Data. Click it.")],
            // The link itself goes to the page.
            act: (go) => document.querySelector('.sidebar a[href="/data"]').addEventListener("click", go, { once: true }),
            back: true,
        },
        {
            page: "/data",
            target: () => document.getElementById("export"),
            title: () => tr("First your sightings"),
            text: () => [tr("Choose the CSV and KML files that you exported from waarnemingen.be or observation.org, and click Load. All your birds are then in the app. No export? Then skip this.")],
        },
        {
            page: "/data",
            target: () => document.getElementById("folders"),
            title: () => tr("Then your photos"),
            text: () => [
                tr("Add your photo folder and click Scan for photos. Then you can start in Review."),
                tr("Good to know: the app moves photos to folders of its own inside your photo folder. Make a backup first, or turn the moving off on this page."),
                tr("You can do this tutorial again from Settings."),
            ],
            next: () => tr("Done"),
            back: true,
        },
    ];

    let step = null;
    let spot = null;
    let card = null;
    let quiet = [];

    /** The number of the step, or "done": then a page from before does not start it again. */
    function remember(number) {
        try {
            sessionStorage.setItem(KEY, number);
        } catch {
            // Without storage the tutorial only lasts as long as this page.
        }
    }

    function remembered() {
        const number = sessionStorage.getItem(KEY) ?? ("tutorial" in document.body.dataset ? "0" : "done");
        return STEPS[number] ? Number(number) : null;
    }

    /** The first step is where you were; the others have a page of their own. */
    const isHere = (number) => !STEPS[number].page || STEPS[number].page === location.pathname;

    function goTo(number) {
        remember(number);
        if (isHere(number)) show(number);
        else location.href = STEPS[number].page;
    }

    function choose(group, go) {
        group.querySelector(".choices").addEventListener("click", (event) => {
            const choice = event.target.closest(".choice");
            if (!choice) return;
            if (choice.value !== group.dataset.practice) {
                card.querySelector(".wrong").textContent = STEPS[step].hint();
                place();
                return;
            }
            showPractice(practice.indexOf(group) + 1);
            go();
        });
    }

    /** Which series you see; past the last one everything is done. */
    function showPractice(number) {
        practice.forEach((group, index) => (group.hidden = index !== number));
        document.getElementById("practice-done").hidden = number < practice.length;
    }

    function languages() {
        const chosen = document.documentElement.lang;
        const buttons = JSON.parse(document.body.dataset.languages).map(([code, name]) => {
            const button = make("button", { type: "button", lang: code }, name);
            button.setAttribute("aria-pressed", String(code === chosen));
            button.addEventListener("click", async () => {
                if (code === chosen) return;
                pick(button);
                remember(step);
                await fetch("/settings/language", { method: "POST", body: new URLSearchParams({ language: code }) }).catch(() => null);
                location.reload();
            });
            return button;
        });
        const group = make("div", { className: "segments" }, ...buttons);
        group.setAttribute("role", "group");
        group.setAttribute("aria-label", tr("Language"));
        return group;
    }

    function show(number) {
        const now = STEPS[number];
        clear();
        step = number;
        const target = now.target?.();
        const last = number === STEPS.length - 1;
        spot = make("div", { className: "spotlight" });
        card = make("dialog", { className: "ask tutorial", tabIndex: -1 }, make("h2", { id: "tutorial-title" }, now.title()),
            ...now.text().map((text) => make("p", {}, text)));
        card.setAttribute("aria-labelledby", "tutorial-title");
        if (now.extra) card.append(now.extra());
        if (now.hint) card.append(make("p", { className: "wrong", role: "status" }));
        const row = make("div", { className: "row" }, make("span", { className: "muted" }, tr("{number} of {total}", { number: number + 1, total: STEPS.length })));
        const button = (text, plain, action) => {
            const made = make("button", { type: "button", className: plain ? "button plain" : "button" }, text);
            made.addEventListener("click", action);
            row.append(made);
            return made;
        };
        if (!last) button(tr("Skip"), true, stop);
        if (now.back) button(tr("Previous"), true, () => goTo(number - 1));
        const next = now.act ? null : button(now.next?.() ?? tr("Next"), false, () => (last ? close() : goTo(number + 1)));
        card.append(row);
        document.body.append(spot, card);
        // Not modal, because the part it is about has to work. An open dialog also switches off the keys of the page.
        card.show();
        isolate(now.act ? target : null);
        (now.view?.() ?? target)?.scrollIntoView({ block: "nearest" });
        // In a small window there is only room for the card if the target is right at the top.
        if (!place()) {
            scrollBy(0, target.getBoundingClientRect().top - barHeight() - 4 * MARGIN);
            place();
        }
        (next ?? card).focus({ preventScroll: true });
        now.act?.(() => step === number && goTo(number + 1));
    }

    /** Only `target` and the card can be used; the rest of the page waits. */
    function isolate(target) {
        for (let part = target ?? card; part !== document.body; part = part.parentElement) {
            for (const other of part.parentElement.children) {
                if (other === part || other === card || other === spot || other.inert) continue;
                other.inert = true;
                quiet.push(other);
            }
        }
    }

    function clear() {
        for (const part of quiet) part.inert = false;
        quiet = [];
        spot?.remove();
        card?.remove();
        spot = card = step = null;
    }

    /** The strip at the top of the window on a Mac, see base.css. */
    const barHeight = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--bar")) || 0;

    /** Puts the light on the target, and the card beside it. False if there is no room for that. */
    function place() {
        if (!card) return true;
        const { target, view = target, below } = STEPS[step];
        const box = target?.()?.getBoundingClientRect();
        const { offsetWidth: width, offsetHeight: height } = card;
        const top = MARGIN + barHeight();
        const [right, bottom] = [document.body.clientWidth - MARGIN - width, innerHeight - MARGIN - height];
        const within = (value, least, most) => Math.max(least, Math.min(value, most));
        spot.classList.toggle("nothing", !box);
        let free = [(innerWidth - width) / 2, (innerHeight - height) / 2];
        if (box) {
            const edge = 6;
            Object.assign(spot.style, { left: `${box.left - edge}px`, top: `${box.top - edge}px`, width: `${box.width + 2 * edge}px`, height: `${box.height + 2 * edge}px` });
            const gap = edge + MARGIN;
            const around = view().getBoundingClientRect();
            const beside = [
                [around.right + gap, around.top],
                [around.left - gap - width, around.top],
                [around.left, around.bottom + gap],
                [around.left, around.top - gap - height],
            ];
            const places = below ? [2, 0, 1, 3] : [0, 1, 2, 3];
            // Along the side it may shift to stay in the window, but not over the target.
            free = places.map((index) => [index, ...beside[index]]).map(([index, left, up]) => (index < 2 ? [left, within(up, top, bottom)] : [within(left, MARGIN, right), up]))
                .find(([left, up]) => left >= MARGIN && left <= right && up >= top && up <= bottom);
        }
        const [x, y] = free ?? [right, bottom];
        Object.assign(card.style, { left: `${within(x, MARGIN, Math.max(MARGIN, right))}px`, top: `${within(y, top, Math.max(top, bottom))}px` });
        return Boolean(free);
    }

    function close() {
        clear();
        remember("done");
        return fetch("/tutorial/done", { method: "POST", keepalive: true }).catch(() => null);
    }

    async function stop() {
        const messages = [["message", tr("You can do this tutorial again from Settings.")]];
        await close();
        if (location.pathname !== PRACTICE) return toast(messages);
        sessionStorage.setItem("messages", JSON.stringify(messages));
        location.replace("/");
    }

    addEventListener("resize", place);
    addEventListener("scroll", place, { capture: true, passive: true });
    new ResizeObserver(place).observe(document.body);
    addEventListener("keydown", (event) => {
        if (step === null || event.repeat) return;
        if (event.key === "Escape") {
            event.preventDefault();
            stop();
            return;
        }
        // The keys of the page are off, but here you practise with them.
        const group = STEPS[step].hint && practice.find((each) => !each.hidden);
        const number = /^choose(\d)$/.exec(Object.keys(shortcuts).find((name) => shortcuts[name] === pressed(event)) ?? "")?.[1];
        if (!group || !number) return;
        event.preventDefault();
        group.querySelectorAll(".choice")[number - 1]?.click();
    });
    document.querySelector("[data-start-tutorial]")?.addEventListener("click", () => goTo(0));

    function begin() {
        let number = remembered();
        // The page to practise on is nothing without the tutorial.
        if (number === null) return location.pathname === PRACTICE ? location.replace("/") : undefined;
        if (!isHere(number)) return location.replace(STEPS[number].page);
        if (practice.length) {
            // After reloading you start practising from the beginning, unless you were done.
            const busy = STEPS.findIndex(({ page }) => page === PRACTICE);
            const done = STEPS.findLastIndex(({ hint }) => hint) + 1;
            if (number < done) number = busy;
            showPractice(number < done ? 0 : practice.length);
            remember(number);
        }
        show(number);
    }
    begin();
    // With the back button the browser can put back a page as it was.
    addEventListener("pageshow", (event) => {
        if (!event.persisted) return;
        clear();
        begin();
    });
})();

/**
 * Line with the total number of species per month, with the new species of the
 * chosen month below it. Choose a month with the mouse, a tap or the arrow keys.
 */
import { tr } from "../language";
import type { GrowthMonth } from "../stats/overview";
import { formatMonth, formatNumber, h, speciesLink } from "./dom";

const HEIGHT = 220;
const TOP = 12;
const RIGHT = 8;
const BOTTOM = 24;
const LEFT = 36;

function svg(tag: string, attributes: Record<string, string | number>, text = ""): SVGElement {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
    node.textContent = text;
    return node;
}

/** Round steps (1, 2, 5, 10, ...) for at most about four lines above zero. */
export function niceStep(max: number): number {
    const rough = Math.max(1, max / 4);
    const power = 10 ** Math.floor(Math.log10(rough));
    return [1, 2, 5, 10].map((factor) => factor * power).find((step) => step >= rough)!;
}

/** Puts the chart in the container and returns the function that shows new figures. */
export function growthChart(container: HTMLElement): (months: GrowthMonth[]) => void {
    let months: GrowthMonth[] = [];
    let selected = 0;
    let width = 0;
    let marker: SVGElement;
    let cursor: SVGElement;

    const plot = h("div", { class: "chart" });
    const caption = h("p", { "aria-live": "polite" });
    const species = h("ul", { class: "new-species" });
    container.append(plot, caption, species);

    const x = (index: number) =>
        months.length === 1 ? (LEFT + width - RIGHT) / 2 : LEFT + (index / (months.length - 1)) * (width - LEFT - RIGHT);
    let top = 1;
    const y = (value: number) => TOP + (1 - value / top) * (HEIGHT - TOP - BOTTOM);

    function select(index: number): void {
        selected = Math.max(0, Math.min(months.length - 1, index));
        const { month, added, total } = months[selected];
        for (const [node, names] of [[cursor, ["x1", "x2"]], [marker, ["cx"]]] as const) {
            for (const name of names) node.setAttribute(name, String(x(selected)));
        }
        marker.setAttribute("cy", String(y(total)));
        const count = added.length === 0 ? tr("no new species") : tr("{count} new", { count: formatNumber(added.length) });
        const sum = tr("{count} species in total", { count: formatNumber(total) }, total === 1 ? "one" : "");
        caption.textContent = `${formatMonth(month)}: ${sum}, ${count}`;
        plot.querySelector("svg")?.setAttribute("aria-valuenow", String(selected));
        plot.querySelector("svg")?.setAttribute("aria-valuetext", caption.textContent);
        species.replaceChildren(...added.map((species) => h("li", {}, speciesLink(species.key, species.name))));
    }

    function draw(): void {
        width = plot.clientWidth;
        if (months.length === 0 || width === 0) return plot.replaceChildren();

        const max = months[months.length - 1].total;
        const step = niceStep(max);
        top = Math.max(step, Math.ceil(max / step) * step);

        const chart = svg("svg", {
            viewBox: `0 0 ${width} ${HEIGHT}`,
            height: HEIGHT,
            tabindex: 0,
            role: "slider",
            "aria-label": tr("Number of species per month; choose a month with the arrow keys"),
            "aria-valuemin": 0,
            "aria-valuemax": months.length - 1,
        });
        for (let value = 0; value <= top; value += step) {
            chart.append(
                svg("line", { class: "grid", x1: LEFT, x2: width - RIGHT, y1: y(value), y2: y(value) }),
                svg("text", { x: LEFT - 8, y: y(value) + 4, "text-anchor": "end" }, formatNumber(value)),
            );
        }

        // As many month names as fit next to each other.
        const every = Math.ceil(months.length / Math.max(2, Math.floor((width - LEFT) / 90)));
        months.forEach(({ month }, index) => {
            if (index % every !== 0) return;
            const anchor = months.length === 1 ? "middle" : index === 0 ? "start" : x(index) > width - 45 ? "end" : "middle";
            chart.append(svg("text", { x: x(index), y: HEIGHT - 6, "text-anchor": anchor }, formatMonth(month)));
        });

        cursor = svg("line", { class: "cursor", y1: TOP, y2: HEIGHT - BOTTOM });
        marker = svg("circle", { class: "marker", r: 5 });
        const points = months.map(({ total }, index) => `${x(index)},${y(total)}`).join(" ");
        chart.append(cursor, svg("polyline", { class: "line", points }), marker);

        const pick = (event: Event) => {
            const offset = (event as PointerEvent).clientX - chart.getBoundingClientRect().left;
            select(Math.round(((offset - LEFT) / (width - LEFT - RIGHT)) * (months.length - 1)));
        };
        // With the mouse, pointing is enough; after a click or tap the names stay.
        chart.addEventListener("pointermove", pick);
        chart.addEventListener("pointerdown", pick);
        chart.addEventListener("keydown", (event) => {
            const key = (event as KeyboardEvent).key;
            const next = { ArrowLeft: selected - 1, ArrowRight: selected + 1, Home: 0, End: months.length - 1 }[key];
            if (next === undefined) return;
            event.preventDefault();
            select(next);
        });

        plot.replaceChildren(chart);
        select(selected);
    }

    new ResizeObserver(() => {
        if (plot.clientWidth !== width) draw();
    }).observe(plot);

    return (next) => {
        months = next;
        // Start at the last month with something new, so there is something to read at once.
        selected = months.reduce((last, month, index) => (month.added.length > 0 ? index : last), 0);
        caption.textContent = "";
        species.replaceChildren();
        draw();
    };
}

/** Horizontal bars with the number next to them, so nothing is shown by colour alone. */
import { formatNumber, h } from "./dom";

export function bars(container: HTMLElement, rows: { label: Node | string; value: number }[]): void {
    const max = Math.max(1, ...rows.map((row) => row.value));
    container.replaceChildren(
        ...rows.map(({ label, value }) => {
            const bar = h("span", { class: "bar", "aria-hidden": "true" });
            bar.style.width = `${(value / max) * 100}%`;
            return h(
                "li",
                {},
                h("span", { class: "bar-label" }, label),
                h("span", { class: "bar-track" }, bar),
                h("span", { class: "bar-value" }, formatNumber(value)),
            );
        }),
    );
}

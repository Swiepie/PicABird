/** A table you can sort by every column, with rows that expand. */
import { tr } from "../language";
import { h } from "./dom";

const DURATION = 200;

/** Slides rows open or shut. A row itself cannot shrink, its contents can. */
function slide(rows: HTMLTableRowElement[], opening: boolean): Promise<unknown> {
    if (rows.length === 0 || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return Promise.resolve();
    const animations = rows.flatMap((row) =>
        Array.from(row.cells).flatMap((cell) => {
            const content = cell.firstElementChild as HTMLElement;
            const closed = { height: "0px", opacity: 0 };
            const open = { height: `${content.offsetHeight}px`, opacity: 1 };
            const style = getComputedStyle(cell);
            const padding = { paddingTop: style.paddingTop, paddingBottom: style.paddingBottom };
            const none = { paddingTop: "0px", paddingBottom: "0px" };
            const options: KeyframeAnimationOptions = { duration: DURATION, easing: "ease-out", fill: opening ? "none" : "forwards" };
            return [
                content.animate(opening ? [closed, open] : [open, closed], options),
                cell.animate(opening ? [none, padding] : [padding, none], options),
            ];
        }),
    );
    return Promise.all(animations.map((animation) => animation.finished));
}

export interface Column<T> {
    title: string;
    value: (row: T) => string | number;
    show?: (row: T) => Node | string;
}

export interface SortState {
    column: number;
    ascending: boolean;
}

export function sortRows<T>(rows: T[], column: Column<T>, ascending: boolean): T[] {
    return [...rows].sort((a, b) => {
        const x = column.value(a);
        const y = column.value(b);
        const order = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "en");
        return ascending ? order : -order;
    });
}

export interface TableOptions<T> {
    columns: Column<T>[];
    rows: T[];
    /** Updated when you click a column heading. */
    sort: SortState;
    children?: (row: T) => T[];
    /** Names of the expanded rows; kept when drawing again. */
    open?: Set<string>;
}

export function renderTable<T>(container: HTMLElement, options: TableOptions<T>): void {
    const { columns, sort, children, open = new Set<string>() } = options;
    const redraw = () => renderTable(container, { ...options, open });
    const numeric = columns.map((column) => options.rows.length > 0 && typeof column.value(options.rows[0]) === "number");
    const cellClass = (index: number): Record<string, string> => (numeric[index] ? { class: "number" } : {});

    const header = columns.map((column, index) => {
        const active = sort.column === index;
        const button = h("button", { type: "button", class: "sort", "data-column": String(index) }, column.title);
        if (active) button.append(h("span", { "aria-hidden": "true" }, sort.ascending ? " ↑" : " ↓"));
        button.addEventListener("click", () => {
            // Numbers start at the highest, text at A.
            sort.ascending = active ? !sort.ascending : !numeric[index];
            sort.column = index;
            redraw();
            container.querySelector<HTMLElement>(`button.sort[data-column="${index}"]`)?.focus();
        });
        const aria: Record<string, string> = active ? { "aria-sort": sort.ascending ? "ascending" : "descending" } : {};
        return h("th", { scope: "col", ...cellClass(index), ...aria }, button);
    });

    const line = (row: T, first: Node | string, className: string): HTMLTableRowElement =>
        h(
            "tr",
            { class: className },
            ...columns.map((column, index) => {
                const content = column.show ? column.show(row) : String(column.value(row));
                // On a phone the column name is next to every number instead of at the top.
                const label: Record<string, string> = index === 0 ? {} : { "data-label": column.title };
                return h("td", cellClass(index), h("div", { class: "cell", ...label }, ...(index === 0 ? [first, content] : [content])));
            }),
        );

    const body: HTMLTableRowElement[] = [];
    for (const row of sortRows(options.rows, columns[sort.column], sort.ascending)) {
        const parts = children?.(row) ?? [];
        if (!children) {
            body.push(line(row, "", ""));
            continue;
        }
        const name = String(columns[0].value(row));
        const isOpen = open.has(name);
        let toggle: HTMLElement = h("span", { class: "toggle" });
        if (parts.length > 0) {
            toggle = h(
                "button",
                { type: "button", class: "toggle", "data-name": name, "aria-expanded": String(isOpen), "aria-label": tr("Sub-areas of {area}", { area: name }) },
                isOpen ? "−" : "+",
            );
            toggle.addEventListener("click", async () => {
                const parts = () =>
                    Array.from(container.querySelectorAll<HTMLTableRowElement>("tr.part")).filter(
                        (part) => part.dataset.parent === name,
                    );
                if (isOpen) {
                    await slide(parts(), false);
                    open.delete(name);
                    redraw();
                } else {
                    open.add(name);
                    redraw();
                    void slide(parts(), true);
                }
                container.querySelector<HTMLElement>(`button.toggle[data-name="${CSS.escape(name)}"]`)?.focus();
            });
        }
        body.push(line(row, toggle, ""));
        if (isOpen) {
            for (const part of sortRows(parts, columns[sort.column], sort.ascending)) {
                const partRow = line(part, "", "part");
                partRow.dataset.parent = name;
                body.push(partRow);
            }
        }
    }

    container.replaceChildren(h("table", { class: "sortable" }, h("thead", {}, h("tr", {}, ...header)), h("tbody", {}, ...body)));
}

/** A text field with suggestions: type a bit and choose from what is left. */
import { tr } from "../language";
import { h } from "./dom";

export interface Choice {
    value: string;
    label: string;
    /** Extra text you can also search on, such as the scientific name. */
    search?: string;
}

/** Without capitals and accents, so that "italie" also finds "Italië". */
const normalize = (text: string): string => text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

/** Every typed word must occur somewhere in the option. */
export function matchChoices(choices: Choice[], query: string): Choice[] {
    const words = normalize(query).split(/\s+/).filter(Boolean);
    return choices.filter((choice) => {
        const text = normalize(`${choice.label} ${choice.search ?? ""}`);
        return words.every((word) => text.includes(word));
    });
}

export class Combobox {
    private selected = "";
    private shown: Choice[] = [];
    private active = -1;
    private readonly list: HTMLUListElement;

    constructor(
        private readonly input: HTMLInputElement,
        private readonly choices: Choice[],
        private readonly onChange: () => void,
    ) {
        this.list = h("ul", { id: `${input.id}-list`, class: "suggestions", role: "listbox" });
        this.list.hidden = true;
        input.after(this.list);
        for (const [name, value] of Object.entries({
            role: "combobox", autocomplete: "off", spellcheck: "false",
            "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": this.list.id,
        })) {
            input.setAttribute(name, value);
        }

        input.addEventListener("focus", () => {
            input.select();
            this.open("");
        });
        input.addEventListener("click", () => this.list.hidden && this.open(""));
        input.addEventListener("input", () => this.open(input.value));
        input.addEventListener("keydown", (event) => this.key(event));
        input.addEventListener("blur", () => this.leave());
        // The filter bar itself listens to "change"; this field reports through onChange.
        input.addEventListener("change", (event) => event.stopPropagation());
        // Without this the field loses focus before the click on a suggestion counts.
        this.list.addEventListener("mousedown", (event) => event.preventDefault());
    }

    get value(): string {
        return this.selected;
    }

    /** A value that does not exist (any more) is dropped. */
    set value(value: string) {
        const choice = this.choices.find((item) => item.value === value);
        this.selected = choice?.value ?? "";
        this.input.value = choice?.label ?? "";
    }

    private open(query: string): void {
        this.shown = matchChoices(this.choices, query);
        this.active = query ? 0 : this.shown.findIndex((choice) => choice.value === this.selected);
        this.list.replaceChildren(
            ...this.shown.map((choice, index) => {
                const item = h("li", { id: `${this.list.id}-${index}`, role: "option" }, choice.label);
                item.addEventListener("click", () => this.choose(choice));
                return item;
            }),
        );
        if (this.shown.length === 0) this.list.append(h("li", { class: "empty" }, tr("Nothing found")));
        this.list.hidden = false;
        this.input.setAttribute("aria-expanded", "true");
        this.highlight(this.active);
    }

    private close(): void {
        this.list.hidden = true;
        this.input.setAttribute("aria-expanded", "false");
        this.input.removeAttribute("aria-activedescendant");
    }

    private highlight(index: number): void {
        this.active = index;
        Array.from(this.list.children).forEach((item, i) => item.setAttribute("aria-selected", String(i === index)));
        const item = index >= 0 ? this.list.children[index] : undefined;
        if (!item) return;
        this.input.setAttribute("aria-activedescendant", item.id);
        item.scrollIntoView({ block: "nearest" });
    }

    private choose(choice: Choice | undefined): void {
        const previous = this.selected;
        this.value = choice?.value ?? "";
        this.close();
        if (this.selected !== previous) this.onChange();
    }

    private key(event: KeyboardEvent): void {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (this.list.hidden) return this.open("");
            const step = event.key === "ArrowDown" ? 1 : -1;
            const count = this.shown.length;
            if (count) this.highlight((this.active + step + count) % count);
        } else if (event.key === "Enter") {
            event.preventDefault();
            if (this.input.value.trim() === "") this.choose(undefined);
            else if (!this.list.hidden && this.shown[this.active]) this.choose(this.shown[this.active]);
        } else if (event.key === "Escape") {
            event.preventDefault();
            this.value = this.selected;
            this.close();
        }
    }

    /** Empty is "all"; a half-typed word only counts if it matches a single option. */
    private leave(): void {
        const text = this.input.value.trim();
        if (!text) return this.choose(undefined);
        const exact = this.choices.find((choice) => normalize(choice.label) === normalize(text));
        const matches = matchChoices(this.choices, text);
        const current = this.choices.find((choice) => choice.value === this.selected);
        this.choose(exact ?? (current?.label === text ? current : matches.length === 1 ? matches[0] : current));
    }
}

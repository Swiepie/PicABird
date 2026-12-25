/** A date field you type in, with a calendar button next to it. */
import { parseDate, toInputDate } from "../stats/dates";
import { element } from "./dom";

export class DateField {
    private current = "";
    private readonly input: HTMLInputElement;
    private readonly picker: HTMLInputElement;

    constructor(id: string, private readonly end: boolean, onChange: () => void) {
        this.input = element<HTMLInputElement>(id);
        const picker = element<HTMLInputElement>(`${id}-picker`);

        this.input.addEventListener("change", (event) => {
            event.stopPropagation();
            const parsed = parseDate(this.input.value, this.end);
            this.input.setAttribute("aria-invalid", String(parsed === null));
            if (parsed === null) return;
            this.value = parsed;
            onChange();
        });
        this.picker = picker;
        // The invisible date field lies over the button. On a touch screen the
        // tap opens the calendar by itself; an iPhone does not do that for a script.
        const open = () => {
            try {
                picker.showPicker();
            } catch {
                // Not every browser can do this.
            }
        };
        // With a mouse, a click on a date field does not open the calendar by itself.
        picker.addEventListener("click", () => window.matchMedia?.("(pointer: fine)").matches && open());
        // For anyone who presses the button with the keyboard.
        element(`${id}-button`).addEventListener("click", open);
        picker.addEventListener("change", (event) => {
            event.stopPropagation();
            this.value = picker.value;
            onChange();
        });
    }

    get value(): string {
        return this.current;
    }

    set value(iso: string) {
        this.current = iso;
        this.input.value = toInputDate(iso);
        this.picker.value = iso;
        this.input.removeAttribute("aria-invalid");
    }
}

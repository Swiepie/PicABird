/** The filter bar. The choice is kept when you go to another page. */
import { tr } from "../language";
import type { Dataset } from "../models/types";
import { wholeYear } from "../stats/dates";
import { type Filters, NO_FILTERS } from "../stats/filter";
import { indexSpecies } from "../stats/species";
import { type Choice, Combobox } from "./combobox";
import { DateField } from "./datefield";
import { element } from "./dom";

const STORAGE_KEY = "filters";

export type HiddenFilter = "species" | "family" | "location";

export function readFilters(): Filters {
    try {
        return { ...NO_FILTERS, ...JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "{}") };
    } catch {
        return { ...NO_FILTERS };
    }
}

export function writeFilters(filters: Filters): void {
    try {
        sessionStorage.setItem(STORAGE_KEY, JSON.stringify(filters));
    } catch {
        // Without storage the filters only work on this page.
    }
}

const byName = (a: string, b: string): number => a.localeCompare(b, "en");

/** The value of the location choice: "g:" is a whole area, "l:" one location. */
export function locationChoices(dataset: Dataset): Choice[] {
    const areas = new Map<string, Dataset["locations"]>();
    for (const location of dataset.locations) {
        const list = areas.get(location.area) ?? [];
        areas.set(location.area, [...list, location]);
    }
    return [...areas.keys()].sort(byName).flatMap((area) => {
        const parts = (areas.get(area) ?? []).filter((location) => location.subarea);
        if (parts.length === 0) return [{ value: `g:${area}`, label: area }];
        return [
            { value: `g:${area}`, label: tr("{area} (all)", { area }) },
            ...parts
                .sort((a, b) => byName(a.subarea, b.subarea))
                .map((location) => ({ value: `l:${location.id}`, label: location.id })),
        ];
    });
}

/** How many filters are on; "from" and "to" count together as one period. */
export function activeCount(filters: Filters): number {
    const { species, family, area, location, from, to } = filters;
    return [species, family, area || location, from || to].filter(Boolean).length;
}

/**
 * Fills the filter bar and calls onChange on every change. Hidden
 * fields (the species choice on the species page) do not count.
 */
export function setupFilters(dataset: Dataset, onChange: (filters: Filters) => void, hidden: HiddenFilter[] = []): Filters {
    const form = element<HTMLFormElement>("filters");
    const reset = element("filter-reset");
    const toggle = element("filter-toggle");
    // On a phone the filters are behind a button, which says how many are on.
    const showActive = (filters: Filters) => {
        const count = activeCount(filters);
        reset.hidden = count === 0;
        toggle.textContent = count === 0 ? tr("Filters") : `${tr("Filters")} (${count})`;
    };

    const groups = [...indexSpecies(dataset).groups.values()].sort((a, b) => byName(a.name, b.name));
    const families = [...new Set(groups.map((group) => group.family))].sort(byName);
    const years = [...new Set(dataset.sightings.map((w) => w.date.slice(0, 4)))].filter(Boolean).sort().reverse();

    const effective = (filters: Filters): Filters => {
        const result = { ...filters };
        for (const name of hidden) {
            result[name] = "";
            if (name === "location") result.area = "";
        }
        return result;
    };
    const update = () => {
        const filters = read();
        writeFilters(filters);
        year.value = wholeYear(filters.from, filters.to);
        showActive(effective(filters));
        onChange(effective(filters));
    };
    const combobox = (id: string, choices: Choice[], changed = update) =>
        new Combobox(element<HTMLInputElement>(id), choices, changed);

    const species = combobox(
        "filter-species",
        groups.map((group) => ({ value: group.key, label: group.name, search: group.key })),
    );
    const family = combobox("filter-family", families.map((name) => ({ value: name, label: name })));
    const location = combobox("filter-location", locationChoices(dataset));
    // Choosing a year fills in the start and end date.
    const year = combobox("filter-year", years.map((year) => ({ value: year, label: year })), () => {
        from.value = year.value && `${year.value}-01-01`;
        to.value = year.value && `${year.value}-12-31`;
        update();
    });
    const from = new DateField("filter-from", false, update);
    const to = new DateField("filter-to", true, update);

    const read = (): Filters => {
        const place = location.value;
        return {
            species: species.value,
            family: family.value,
            from: from.value,
            to: to.value,
            area: place.startsWith("g:") ? place.slice(2) : "",
            location: place.startsWith("l:") ? place.slice(2) : "",
        };
    };
    const fill = (filters: Filters) => {
        species.value = filters.species;
        family.value = filters.family;
        location.value = filters.location ? `l:${filters.location}` : filters.area ? `g:${filters.area}` : "";
        from.value = filters.from;
        to.value = filters.to;
        year.value = wholeYear(filters.from, filters.to);
    };

    fill(readFilters());
    for (const name of hidden) element(`field-${name}`).hidden = true;

    form.addEventListener("submit", (event) => event.preventDefault());
    reset.addEventListener("click", () => {
        fill({ ...NO_FILTERS });
        update();
    });

    const initial = read();
    showActive(effective(initial));
    toggle.addEventListener("click", () => {
        toggle.setAttribute("aria-expanded", String(form.classList.toggle("open")));
    });
    toggle.hidden = false;
    form.hidden = false;
    return effective(initial);
}

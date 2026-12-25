/** The species table: on the species page and on a location page. */
import type { SpeciesRow } from "../stats/speciesList";
import { formatDate, formatNumber, h, speciesLink } from "./dom";
import type { Column } from "./table";

export const speciesColumns: Column<SpeciesRow>[] = [
    {
        title: "Species",
        value: (row) => row.name,
        show: (row) =>
            h("span", {}, speciesLink(row.key, row.name), ...(row.hybrid ? [h("span", { class: "muted" }, " (does not count)")] : [])),
    },
    { title: "Times seen", value: (row) => row.sightings, show: (row) => formatNumber(row.sightings) },
    { title: "First seen", value: (row) => row.first, show: (row) => formatDate(row.first) },
    { title: "Last seen", value: (row) => row.last, show: (row) => formatDate(row.last) },
];

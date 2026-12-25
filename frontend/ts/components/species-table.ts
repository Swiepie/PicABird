/** The species table: on the species page and on a location page. */
import { tr } from "../language";
import type { SpeciesRow } from "../stats/speciesList";
import { formatDate, formatNumber, h, speciesLink } from "./dom";
import type { Column } from "./table";

export const speciesColumns: Column<SpeciesRow>[] = [
    {
        title: tr("Species", {}, "one"),
        value: (row) => row.name,
        show: (row) =>
            h("span", {}, speciesLink(row.key, row.name), ...(row.hybrid ? [h("span", { class: "muted" }, ` ${tr("(not counted)")}`)] : [])),
    },
    { title: tr("Times seen"), value: (row) => row.sightings, show: (row) => formatNumber(row.sightings) },
    { title: tr("First seen"), value: (row) => row.first, show: (row) => formatDate(row.first) },
    { title: tr("Last seen"), value: (row) => row.last, show: (row) => formatDate(row.last) },
];

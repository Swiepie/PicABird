import { element, formatNumber, locationLink } from "../components/dom";
import { startPage } from "../components/page";
import { type Column, renderTable, type SortState } from "../components/table";
import { tr } from "../language";
import { type AreaStats, compareAreas, type PlaceStats } from "../stats/locations";

const sort: SortState = { column: 1, ascending: false };
const open = new Set<string>();

const count = (title: string, value: (row: PlaceStats) => number): Column<PlaceStats> => ({
    title,
    value,
    show: (row) => formatNumber(value(row)),
});

const columns: Column<PlaceStats>[] = [
    {
        title: tr("Area"),
        value: (row) => row.name,
        show: (row) => locationLink(row.locationId ? { l: row.locationId } : { g: row.name }, row.name),
    },
    count(tr("Visits"), (row) => row.visits),
    count(tr("Species"), (row) => row.species),
    count(tr("New species"), (row) => row.newSpecies),
    count(tr("Sightings"), (row) => row.sightings),
];

startPage({
    render: (dataset, selection) => {
        renderTable<PlaceStats>(element("location-table"), {
            columns,
            rows: compareAreas(dataset, selection),
            sort,
            open,
            children: (row) => (row as AreaStats).subareas ?? [],
        });
    },
});

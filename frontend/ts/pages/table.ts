import { element, formatNumber } from "../components/dom";
import { startPage } from "../components/page";
import { speciesColumns } from "../components/species-table";
import { renderTable, type SortState } from "../components/table";
import { tr } from "../language";
import { speciesList } from "../stats/speciesList";

const sort: SortState = { column: 1, ascending: false };

startPage({
    render: (dataset, selection) => {
        const rows = speciesList(dataset, selection);
        const counted = rows.filter((row) => !row.hybrid).length;
        element("species-count").textContent = 
            tr("{count} species", { count: formatNumber(counted) }, counted === 1 ? "one" : "");
        renderTable(element("species-table"), { columns: speciesColumns, rows, sort });
    },
});

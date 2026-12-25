import { bars } from "../components/bars";
import { element, formatMonth, speciesLink, statTiles } from "../components/dom";
import { growthChart } from "../components/growth-chart";
import { startPage } from "../components/page";
import { locale, tr } from "../language";
import { overview } from "../stats/overview";

const WEEKDAYS = [tr("Monday"), tr("Tuesday"), tr("Wednesday"), tr("Thursday"), tr("Friday"), tr("Saturday"), tr("Sunday")];

const growth = growthChart(element("growth"));

startPage({
    render: (dataset, selection) => {
        const totals = overview(dataset, selection);
        statTiles(element("totals"), [
            [tr("Sightings"), totals.sightings],
            [tr("Species"), totals.species],
            [tr("Areas"), totals.areas],
            [tr("Days out"), totals.days],
        ]);
        bars(
            element("top-species"),
            totals.topSpecies.map((row) => ({ label: speciesLink(row.key, row.name), value: row.sightings })),
        );
        growth(totals.growth);

        const most = Math.max(...totals.perWeekday);
        const busiest = WEEKDAYS.filter((_, day) => totals.perWeekday[day] === most);
        element("busiest-day").textContent =
            most > 0 ? tr("You had the most sightings on {days}.", { days: new Intl.ListFormat(locale()).format(busiest) }) : "";
        bars(
            element("per-weekday"),
            totals.perWeekday.map((value, day) => ({ label: WEEKDAYS[day], value })),
        );
        bars(
            element("per-month"),
            totals.perMonth.map((row) => ({ label: formatMonth(row.month), value: row.sightings })),
        );
    },
});

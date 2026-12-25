/** Dates you type yourself: a day, a month or a year. */

const pad = (value: number): string => String(value).padStart(2, "0");

/**
 * "3/5/2025", "3-5-2025", "2025-05-03", "5/2025" or "2025" to YYYY-MM-DD.
 * For a month or year, `end` picks the last day instead of the first.
 * Returns "" for empty text and null if it is not an existing date.
 */
export function parseDate(text: string, end: boolean): string | null {
    const value = text.trim();
    if (!value) return "";

    let year: number;
    let month: number | undefined;
    let day: number | undefined;
    const iso = value.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
    if (iso) {
        [year, month, day] = iso.slice(1).map(Number);
    } else {
        const match = value.match(/^(?:(?:(\d{1,2})[/.\- ])?(\d{1,2})[/.\- ])?(\d{4})$/);
        if (!match) return null;
        day = match[1] ? Number(match[1]) : undefined;
        month = match[2] ? Number(match[2]) : undefined;
        year = Number(match[3]);
    }

    month ??= end ? 12 : 1;
    if (month < 1 || month > 12) return null;
    const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
    day ??= end ? lastDay : 1;
    if (day < 1 || day > lastDay) return null;
    return `${year}-${pad(month)}-${pad(day)}`;
}

/** YYYY-MM-DD to DD/MM/YYYY, the way you type it. */
export function toInputDate(iso: string): string {
    return iso ? iso.split("-").reverse().join("/") : "";
}

/** The year if the period is exactly one calendar year, otherwise "". */
export function wholeYear(from: string, to: string): string {
    const year = from.slice(0, 4);
    return year && from === `${year}-01-01` && to === `${year}-12-31` ? year : "";
}

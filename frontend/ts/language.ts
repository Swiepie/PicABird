/** The language of the page, from static/language.js. */
type Values = Record<string, string | number>;

declare global {
    interface Window {
        tr(text: string, values?: Values, context?: string): string;
        trn(count: number, one: string, many: string, values?: Values): string;
    }
}

/** The text in the chosen language, with `values` filled in for {names}. */
export const tr: Window["tr"] = (text, values, context) => window.tr(text, values, context);
/** Singular or plural. {count} is filled in by itself. */
export const trn: Window["trn"] = (count, one, many, values) => window.trn(count, one, many, values);
/** For numbers and dates. */
export const locale = (): string => (document.documentElement.lang === "nl" ? "nl-BE" : "en-GB");

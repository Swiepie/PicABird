// The language of the page. The English texts are in the code itself; window.TEXTS has the translations, see language.py.

/** The text in the chosen language, with `values` filled in for {names}. `context`: see language.py. */
function tr(text, values = {}, context = "") {
    const found = window.TEXTS?.[context ? `${text} [${context}]` : text] ?? text;
    return found.replace(/\{(\w+)\}/g, (whole, name) => values[name] ?? whole);
}

/** Singular or plural. {count} is filled in by itself. */
function trn(count, one, many, values = {}) {
    return tr(count === 1 ? one : many, { count, ...values });
}

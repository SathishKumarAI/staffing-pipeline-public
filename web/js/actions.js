/* Who handles which button. Three document listeners live in main.js; this is
   the table they look in.

   Before this, one 70-line listener knew every button in the app, so changing
   any screen meant reading all of them. Now a view registers its own and owns
   its own file.

   Keys are `data-` attribute names in camelCase, exactly as `dataset` reports
   them: `<button data-done="4">` is `click.done`. `byId` is for the handful of
   controls that are one-of-a-kind rather than one-per-row. */

export const click = {};      // dataset key -> (value, element) => any
export const clickById = {};  // element id  -> (element) => any
export const change = {};     // dataset key -> (element) => any
export const changeById = {}; // element id  -> (element) => any

/** First registered dataset key present on the element wins.
 *  Elements never carry two action attributes, so "first" is unambiguous in
 *  practice; if one ever does, this makes the collision deterministic rather
 *  than dependent on attribute order in the HTML. */
export function match(table, element) {
  for (const key of Object.keys(table)) {
    if (element.dataset[key] !== undefined) return { key, run: table[key] };
  }
  return null;
}

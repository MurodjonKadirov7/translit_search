/** @odoo-module alias=@web/core/l10n/utils/normalize default=false */

/*
 * License: this file contains code copied from Odoo (web/static/src/core/l10n/utils/normalize.js),
 * Copyright (c) Odoo S.A., licensed under the GNU LGPL v3
 * (https://www.gnu.org/licenses/lgpl-3.0.html). The copied parts stay under
 * the LGPL v3; the transliteration code added by todoo.uz is licensed under
 * LGPL-3 like the rest of this module.
 */

/**
 * Drop-in replacement of web/static/src/core/l10n/utils/normalize.js (swapped
 * in by the "replace" asset directives of the manifest), so every client-side
 * search that goes through `normalize` (command palette, app and menu search,
 * settings search, fuzzyLookup, Point of Sale products and customers, Discuss,
 * website...) matches Cyrillic and Latin spellings alike, like the server-side
 * `ilike` does.
 *
 * The fold is the same as `fold()` in models/translit_fold.py, in the same
 * order (fold first, then core's folding: it would strip the breve/diaeresis of
 * ё/й/ў before the fold sees them). Keep both tables in sync.
 *
 * @typedef {{
 *  match: string;
 *  start: number;
 *  end: number;
 * }} NormalizedMatchResult
 */

// step 1: Cyrillic (Russian + Uzbek) -> Latin. Multi-letter first, then one-to-one.
const CYRILLIC_MULTI = [
    ["ё", "yo"], ["я", "ya"], ["ю", "yu"],
    ["ж", "zh"], ["ш", "sh"], ["щ", "sh"], ["ч", "ch"], ["ц", "ts"],
];
const CYRILLIC_SINGLE = new Map([
    ["а", "a"], ["б", "b"], ["в", "v"], ["г", "g"], ["д", "d"], ["е", "e"], ["з", "z"],
    ["и", "i"], ["й", "y"], ["к", "k"], ["л", "l"], ["м", "m"], ["н", "n"], ["о", "o"],
    ["п", "p"], ["р", "r"], ["с", "s"], ["т", "t"], ["у", "u"], ["ф", "f"], ["х", "h"],
    ["ы", "y"], ["э", "e"], ["ў", "o"], ["ғ", "g"], ["қ", "q"], ["ҳ", "h"],
]);
// dropped on both sides: hard/soft signs and the apostrophes of Uzbek Latin (o', g')
const DROPPED = new Set(["ъ", "ь", "'", "’", "‘", "ʻ", "ʼ", "`", "´"]);
// step 2: unify Latin spellings (typed Latin and transliterated Cyrillic alike)
const LATIN_MULTI = [
    ["shch", "sh"], ["sch", "sh"], ["zh", "j"], ["kh", "h"], ["ts", "c"], ["ye", "e"],
];
const LATIN_SINGLE = new Map([["x", "h"], ["q", "k"], ["w", "v"], ["y", "i"]]);

const CYRILLIC_ONE_CHAR = new Map([...CYRILLIC_MULTI, ...CYRILLIC_SINGLE]);
const MARK = /^\p{M}$/u;

/**
 * Cyrillic transliteration of one (case-folded) character; the Cyrillic rules
 * all have a single-character source, so this is the same per character as on
 * a whole string.
 *
 * @param {string} char
 * @returns {string}
 */
function transliterateChar(char) {
    if (DROPPED.has(char)) {
        return "";
    }
    return CYRILLIC_ONE_CHAR.get(char) ?? char;
}

/**
 * Applies the Latin rules to a list of units, each one a piece of folded text
 * with the range of source codepoints it comes from. Digraphs merge the ranges
 * of the units they span, so a match can always be mapped back to the source.
 *
 * @param {{ text: string, start: number, end: number }[]} units one char each
 * @returns {{ text: string, start: number, end: number }[]}
 */
function applyLatinRules(units) {
    for (const [from, to] of LATIN_MULTI) {
        const result = [];
        let i = 0;
        while (i < units.length) {
            let j = 0;
            while (j < from.length && i + j < units.length && units[i + j].text === from[j]) {
                j++;
            }
            if (j === from.length) {
                const start = units[i].start;
                const end = units[i + j - 1].end;
                for (const char of to) {
                    result.push({ text: char, start, end });
                }
                i += j;
            } else {
                result.push(units[i]);
                i++;
            }
        }
        units = result;
    }
    return units.map((u) => ({ ...u, text: LATIN_SINGLE.get(u.text) ?? u.text }));
}

/**
 * Folded units of a string, each character of the result with the range of
 * source codepoints it comes from.
 *
 * @param {string[]} codepoints
 * @returns {{ text: string, start: number, end: number }[]}
 */
function foldUnits(codepoints) {
    let units = [];
    const translit = (text) => Array.from(text.normalize("NFKC").toLowerCase(), transliterateChar);
    for (let index = 0; index < codepoints.length; index++) {
        // a letter and its combining marks are composed together, as normalize()
        // does on the whole string: NFD "е" + U+0308 must fold like "ё"
        let last = index + 1;
        while (last < codepoints.length && MARK.test(codepoints[last])) {
            last++;
        }
        const chars = translit(codepoints.slice(index, last).join(""));
        // the marks only belong to the match when they change the letter's fold
        // (ё, й, ў); otherwise the range stays on the base letter, as in core
        const end =
            last > index + 1 && baseNormalize(chars.join("")) !== baseNormalize(translit(codepoints[index]).join(""))
                ? last
                : index + 1;
        for (const out of chars.join("")) {
            units.push({ text: out, start: index, end });
        }
        index = last - 1;
    }
    units = applyLatinRules(units);
    const result = [];
    for (const unit of units) {
        for (const char of baseNormalize(unit.text)) {
            result.push({ text: char, start: unit.start, end: unit.end });
        }
    }
    return result;
}

/**
 * Normalizes a string for use in comparison.
 *
 * @example
 * normalize("déçûmes") === normalize("DECUMES")
 * normalize("Scleßin") === normalize("Sclessin")
 * normalize("жидкий") === normalize("jidkiy")
 * normalize("Хлеб") === normalize("khleb")
 * normalize("Ғишт") === normalize("g'isht")
 *
 * @param {string} str
 * @returns {string}
 */
export function normalize(str) {
    if (!str) {
        return "";
    }
    // lower() as in the Python fold, before core's folding below
    let s = str.normalize("NFKC").toLowerCase();
    for (const [from, to] of CYRILLIC_MULTI) {
        s = s.replaceAll(from, to);
    }
    s = Array.from(s, transliterateChar).join("");
    for (const [from, to] of LATIN_MULTI) {
        s = s.replaceAll(from, to);
    }
    s = Array.from(s, (char) => LATIN_SINGLE.get(char) ?? char).join("");
    return baseNormalize(s);
}

/**
 * Searches for "substr" in "src". The search is performed on normalized strings
 * so that "ce" can match "Cédric" and "jidk" can match "Жидкий".
 *
 * @param {string} src
 * @param {string} substr
 * @returns {NormalizedMatchResult}
 */
export function normalizedMatch(src, substr) {
    if (!substr) {
        return { start: 0, end: 0, match: "" };
    }
    const srcAsCodepoints = Array.from(src);
    const units = foldUnits(srcAsCodepoints);
    const needle = Array.from(normalize(substr));
    if (!needle.length) {
        return { start: 0, end: 0, match: "" };
    }
    for (let i = 0; i + needle.length <= units.length; ++i) {
        let j = 0;
        while (j < needle.length && units[i + j].text === needle[j]) {
            j++;
        }
        if (j === needle.length) {
            const first = units[i].start;
            const last = units[i + j - 1].end;
            const start = srcAsCodepoints.slice(0, first).join("").length;
            const match = srcAsCodepoints.slice(first, last).join("");
            return { start, end: start + match.length, match };
        }
    }
    return { start: -1, end: -1, match: "" };
}

/**
 * Searches for "substr" in "src" as is done in normalizedMatch
 * but returns an array of all successful matches
 *
 * @param {string} src
 * @param {string} substr
 * @returns {NormalizedMatchResult[]}
 */
export function normalizedMatches(src, substr) {
    const matches = [];
    let index = 0;
    while (src.length) {
        const { start, end, match } = normalizedMatch(src, substr);
        if (match) {
            matches.push({ start: index + start, end: index + end, match });
            index += end;
            src = src.slice(end);
        } else {
            break;
        }
    }
    return matches;
}

// Core's normalize() of 20.0, unchanged (web/static/src/core/l10n/utils/normalize.js:23-78),
// renamed baseNormalize: applied after the Cyrillic/Latin fold.

const CUSTOM_FOLDINGS = {
    ß: "ss",
    æ: "ae",
    œ: "oe",
    ø: "o",
    ħ: "h",
    đ: "d",
    ð: "d",
    ł: "l",
    ŋ: "n",
    ŧ: "t",
    þ: "th",
    "·": "",
    ŀ: "l",
    ı: "i",
};

const FOLDING_REGEX = new RegExp(`[${Object.keys(CUSTOM_FOLDINGS).join("")}]`, "gu");

const STRIP_REGEX = /[\u0300-\u036f\p{Cf}]/gu;

const ASCII_SAFE_REGEX = /^[\x20-\x7E]*$/;

function baseNormalize(str) {
    if (!str) {
        return "";
    }
    if (ASCII_SAFE_REGEX.test(str)) {
        return str.toLowerCase();
    }
    return str
        .normalize("NFKD")
        .replace(STRIP_REGEX, "")
        .toLowerCase()
        .replace(FOLDING_REGEX, (m) => CUSTOM_FOLDINGS[m]);
}

# Cyrillic Latin Search | Transliteration

Odoo 18. Depends on `base` and `web` only.

Every case-insensitive text search (`ilike`) in the system — search bar,
many2one drop-downs, filters, product lines on sale/purchase orders, any
model, any Char/Text/Html field, translated fields included — matches
Cyrillic and Latin spellings alike: `jidkiy`, `zhidkiy` and `жидкий` are
the same search; so are `xleb` / `khleb` / `хлеб`, `g'isht` / `ғишт`.

## Branches

- `18.0` - Odoo 18 module
- `19.0` - Odoo 19 module
- `20.0` - Odoo 20 module

## How

Odoo wraps both sides of an `ilike` comparison with `registry.unaccent`.
This module wraps that with the PostgreSQL function `translit_fold(text)`
(created by the module's `init()`, IMMUTABLE), which lowercases,
transliterates Cyrillic to Latin and unifies Latin spellings of the same
sound (ж=j=zh, х=h=x=kh, и=ы=й=i=y, ц=ts=c, щ=sh, ъ/ь/apostrophes dropped,
ў=o', ғ=g', қ=q, ҳ=h). The same fold exists in Python for in-memory
`filtered_domain`; a test checks both agree.

The hook is inert in databases where the module is not installed;
uninstalling drops the SQL function.

## Client-side searches

Searches the web client runs in the browser (command palette, app and menu
search, settings search, Point of Sale products and customers, Discuss...) all compare
strings through `unaccent` of `@web/core/utils/strings` in Odoo 18. The
manifest swaps that file, with `replace` asset directives, for
`static/src/core/strings.js`: core's file with `unaccent` applying the same
fold first on case-insensitive calls. A test checks its tables match the
Python ones.

## Notes

* Only `ilike` / `=ilike` are affected; `like` stays exact.
* The fold is tolerant on purpose (more matches, e.g. мир/мыр).
* On install/update the module rebuilds every trigram index with
  `translit_fold`, so indexed fields (product / partner names, references...)
  keep using their index. Existing data needs no migration: the fold is
  applied at query time.

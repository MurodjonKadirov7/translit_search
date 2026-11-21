# Copyright todoo.uz. License OPL-1 (Odoo Proprietary License v1.0).
{
    'name': 'Cyrillic Latin Search | Transliteration',
    'version': '20.0.1.0.0',
    'category': 'Extra Tools',
    'summary': 'Russian keyboard layout search: type in Latin, find Cyrillic '
               'records and vice versa (translit): "xleb" finds "хлеб"',
    'description': """
Cyrillic Latin Search | Transliteration
=======================================
Every case-insensitive text search (``ilike``: the search bar, many2one
drop-downs, filters, product lines on sales and purchase orders...) matches
Cyrillic and Latin spellings of the same word, in any text field of any
model. Cyrillic is folded to one canonical Latin form on
both sides of the comparison, with a tolerant mapping (ж = j = zh,
х = h = x = kh, и = ы = й = i = y, ц = ts = c, ў = o', ғ = g', қ = q,
ҳ = h ...), so "jidkiy", "zhidkiy" and "жидкий" are the same search.

Implemented once at ORM level: the PostgreSQL function ``translit_fold`` is
added to the ``unaccent`` wrapper Odoo already applies to ``ilike``
comparisons. No per-model code, no data migration; trigram indexes are
rebuilt on install so indexed searches stay fast.
""",
    'author': 'todoo.uz',
    'website': 'https://todoo.uz',
    'support': 'info@todoo.uz',
    'license': 'OPL-1',
    'price': 5.00,
    'currency': 'USD',
    'images': ['static/description/banner.png'],
    # web: its assets must be loaded before ours for the 'replace' below.
    'depends': ['base', 'web'],
    'data': [],
    # Client-side searches (command palette, POS products/customers, settings,
    # Discuss, website...) all go through web's `normalize`: it is swapped for
    # a folding one in every bundle that ships web/static/src/core.
    # spreadsheet.public_spreadsheet is not listed: in 20.0 it includes
    # web.assets_frontend (spreadsheet/__manifest__.py), which already gets the
    # replacement, and a second 'replace' would not find its target.
    'assets': {
        'web._assets_core': [
            ('replace', 'web/static/src/core/l10n/utils/normalize.js',
             'translit_search/static/src/core/normalize.js'),
        ],
        'web.assets_frontend': [
            ('replace', 'web/static/src/core/l10n/utils/normalize.js',
             'translit_search/static/src/core/normalize.js'),
        ],
        'project.webclient': [
            ('replace', 'web/static/src/core/l10n/utils/normalize.js',
             'translit_search/static/src/core/normalize.js'),
        ],
        'mrp_subcontracting.webclient': [
            ('replace', 'web/static/src/core/l10n/utils/normalize.js',
             'translit_search/static/src/core/normalize.js'),
        ],
        'website_slides.slide_embed_assets': [
            ('replace', 'web/static/src/core/l10n/utils/normalize.js',
             'translit_search/static/src/core/normalize.js'),
        ],
    },
    'post_load': 'post_load',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}

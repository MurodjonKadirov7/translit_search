import re

from odoo.tests import TransactionCase, tagged
from odoo.tools.misc import file_open

from odoo.addons.translit_search.models.translit_fold import (
    CYRILLIC_MULTI, CYRILLIC_SINGLE, DROPPED, LATIN_MULTI, LATIN_SINGLE, fold,
)

SAMPLES = [
    'жидкий', 'jidkiy', 'zhidkiy', 'Жидкое мыло 5л', 'Ғишт', "g'isht", 'Oʻzbekiston', 'Ўзбекистон',
    'Хлеб', 'xleb', 'khleb', 'Цена', 'tsena', 'Щётка', 'shchyotka', 'Чай', 'chay', 'Ёлка', 'yolka',
    "o'q", 'ўқ', 'Company & Co. 100%', 'Ünïcode', '',
]


@tagged('post_install', '-at_install')
class TestTranslitSearch(TransactionCase):

    def test_sql_and_python_fold_agree(self):
        for sample in SAMPLES:
            self.env.cr.execute("SELECT translit_fold(%s)", (sample,))
            self.assertEqual(self.env.cr.fetchone()[0], fold(sample), sample)

    def test_js_tables_match_python(self):
        """static/src/core/normalize.js folds client-side searches with its own
        copy of the tables; both copies must stay identical."""
        with file_open('translit_search/static/src/core/normalize.js') as f:
            js = f.read()

        def pairs(name):
            body = re.search(r'const %s = (?:new Map\()?\[(.*?)\]\)?;' % name, js, re.S).group(1)
            return re.findall(r'\["([^"]*)", "([^"]*)"\]', body)

        self.assertEqual(pairs('CYRILLIC_MULTI'), CYRILLIC_MULTI)
        self.assertEqual(dict(pairs('CYRILLIC_SINGLE')), CYRILLIC_SINGLE)
        self.assertEqual(pairs('LATIN_MULTI'), LATIN_MULTI)
        self.assertEqual(dict(pairs('LATIN_SINGLE')), LATIN_SINGLE)
        dropped = re.search(r'const DROPPED = new Set\(\[(.*?)\]\);', js, re.S).group(1)
        self.assertEqual(set(re.findall(r'"([^"]*)"', dropped)), set(DROPPED))

    def test_fold_examples(self):
        self.assertEqual(fold('жидкий'), fold('jidkiy'))
        self.assertEqual(fold('жидкий'), fold('zhidkiy'))
        self.assertEqual(fold('Хлеб'), fold('xleb'))
        self.assertEqual(fold('Хлеб'), fold('khleb'))
        self.assertEqual(fold('Ғишт'), fold("g'isht"))
        self.assertEqual(fold('Ўзбекистон'), fold("O‘zbekiston"))
        self.assertEqual(fold('Щётка'), fold('shchyotka'))
        self.assertEqual(fold('Цена'), fold('tsena'))
        self.assertEqual(fold('%жид_'), '%jid_')  # SQL wildcards survive

    def test_search_finds_cyrillic_with_latin_and_back(self):
        Partner = self.env['res.partner']
        cyr = Partner.create({'name': 'Жидкое мыло Ташкент'})
        lat = Partner.create({'name': 'Jidkoe milo Tashkent'})
        # 'Жидкое' (-ое) va 'jidkiy' (-ий) turli so'z shakli: fold('Жидкое') = 'jidkoe',
        # fold('jidkiy') = 'jidkii' -- substring emas, shuning uchun term shu nomga mos bo'lishi kerak
        for term in ('jidkoe', 'zhidkoe', 'жидк', 'milo', 'мыло', 'tashkent', 'ташкент', 'jidkoye'):
            found = Partner.search([('name', 'ilike', term)])
            self.assertIn(cyr, found, term)
            self.assertIn(lat, found, term)
        # "jidkiy" -> "жидкий" (manifest misoli), -ий shakli bilan
        cyr_iy = Partner.create({'name': 'Жидкий азот'})
        for term in ('jidkiy', 'zhidkiy', 'jidkii', 'ЖИДКИЙ'):
            found = Partner.search([('name', 'ilike', term)])
            self.assertIn(cyr_iy, found, term)
            self.assertNotIn(cyr, found, term)
        # name_search (many2one drop-down) goes through the same path
        self.assertIn(cyr.id, [r[0] for r in Partner.name_search('jidk')])
        # in-memory filtering uses the Python fold
        self.assertEqual((cyr | lat).filtered_domain([('name', 'ilike', 'JIDK')]), cyr | lat)
        # letters unaccent alters (ё -> е, й -> и, ў -> у) must be folded before unaccent runs
        yolka = Partner.create({'name': 'Ёлка Ўзбекистон'})
        for term in ('yolka', 'ёлка', "o'zbek", 'ўзбек'):
            self.assertIn(yolka, Partner.search([('name', 'ilike', term)]), term)
            self.assertIn(yolka, yolka.filtered_domain([('name', 'ilike', term)]), term)
        # case-sensitive 'like' is untouched
        self.assertNotIn(cyr, Partner.search([('name', 'like', 'jidk')]))

    def test_translated_field(self):
        product = self.env['product.template'].create({'name': 'Хлеб Бородинский'}) \
            if 'product.template' in self.env else None
        if product is None:
            self.skipTest('product not installed')
        self.assertIn(product, self.env['product.template'].search([('name', 'ilike', 'xleb borodin')]))

    def test_trigram_indexes_use_fold(self):
        from odoo.modules.db import FunctionStatus
        registry = self.env.registry
        if not registry.has_trigram or registry.has_unaccent != FunctionStatus.INDEXABLE:
            self.skipTest('pg_trgm or immutable unaccent not installed')
        from odoo.tools.sql import make_index_name
        registry = self.env.registry
        names = [make_index_name(Model._table, f.name)
                 for Model in registry.models.values() if Model._auto and not Model._abstract
                 for f in Model._fields.values() if f.index == 'trigram']
        self.assertTrue(names, 'no trigram-indexed field in this database')
        self.env.cr.execute("SELECT indexname, indexdef FROM pg_indexes WHERE indexname IN %s", (tuple(names),))
        rows = self.env.cr.fetchall()
        self.assertTrue(rows)
        self.assertFalse([n for n, d in rows if 'translit_fold' not in d], "registry trigram indexes without translit_fold")

"""Cyrillic/Latin-insensitive text search.

Both sides of every ``ilike`` comparison are folded to one canonical Latin
form: Cyrillic letters are transliterated, then Latin spellings that stand
for the same sound are unified (``zh``/``j``, ``kh``/``x``/``h``, ``y``/``i``,
...).  The same fold exists twice, kept in sync by the tests:

* ``translit_fold(text)`` in PostgreSQL, used in SQL queries;
* :func:`fold` in Python, used by ``filtered_domain`` on in-memory records.

Odoo already wraps ``ilike`` operands with ``registry.unaccent``; this module
wraps that wrapper (see :func:`post_load`), so it works for every model and
every Char/Text/Html field, translated fields included, with no per-model
code.  The wrapper is inert in databases where the module is not installed.
"""
import logging
import re

import psycopg2.sql

from odoo import models
from odoo.tools import SQL
from odoo.tools.sql import drop_index, make_index_name

_logger = logging.getLogger(__name__)

MODULE = 'translit_search'
SQL_FUNCTION = 'translit_fold'

# step 1: Cyrillic (Russian + Uzbek) -> Latin.  Multi-letter first, then one-to-one.
CYRILLIC_MULTI = [
    ('ё', 'yo'), ('я', 'ya'), ('ю', 'yu'),
    ('ж', 'zh'), ('ш', 'sh'), ('щ', 'sh'), ('ч', 'ch'), ('ц', 'ts'),
]
CYRILLIC_SINGLE = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'з': 'z', 'и': 'i', 'й': 'y',
    'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't',
    'у': 'u', 'ф': 'f', 'х': 'h', 'ы': 'y', 'э': 'e',
    'ў': 'o', 'ғ': 'g', 'қ': 'q', 'ҳ': 'h',
}
# characters dropped on both sides: hard/soft signs and the apostrophes of Uzbek Latin (o', g')
DROPPED = "ъь'’‘ʻʼ`´"
# step 2: unify Latin spellings (applied to typed Latin and to transliterated Cyrillic alike)
LATIN_MULTI = [
    ('shch', 'sh'), ('sch', 'sh'), ('zh', 'j'), ('kh', 'h'), ('ts', 'c'), ('ye', 'e'),
]
LATIN_SINGLE = {'x': 'h', 'q': 'k', 'w': 'v', 'y': 'i'}


def fold(text):
    """Canonical form of ``text`` for Cyrillic/Latin-insensitive comparison (Python side)."""
    if not text:
        return text
    s = str(text).lower()
    for a, b in CYRILLIC_MULTI:
        s = s.replace(a, b)
    s = s.translate(str.maketrans(CYRILLIC_SINGLE) | {ord(c): None for c in DROPPED})
    for a, b in LATIN_MULTI:
        s = s.replace(a, b)
    return s.translate(str.maketrans(LATIN_SINGLE))


def _sql_expression(arg):
    """Same fold as :func:`fold`, as a PostgreSQL expression over ``arg``."""
    def lit(s):
        return "'" + s.replace("'", "''") + "'"
    # lower() only folds ASCII when the database LC_CTYPE is 'C', so upper-case
    # Cyrillic is mapped explicitly as well (Python's str.lower() needs no such help)
    expr = "lower(%s)" % arg
    for a, b in CYRILLIC_MULTI:
        expr = "replace(%s, %s, %s)" % (expr, lit(a), lit(b))
        expr = "replace(%s, %s, %s)" % (expr, lit(a.upper()), lit(b))
    singles = ''.join(CYRILLIC_SINGLE) + ''.join(CYRILLIC_SINGLE).upper()
    values = ''.join(CYRILLIC_SINGLE.values()) * 2
    expr = "translate(%s, %s, %s)" % (expr, lit(singles + DROPPED), lit(values))
    for a, b in LATIN_MULTI:
        expr = "replace(%s, %s, %s)" % (expr, lit(a), lit(b))
    expr = "translate(%s, %s, %s)" % (expr, lit(''.join(LATIN_SINGLE)), lit(''.join(LATIN_SINGLE.values())))
    return expr


def create_sql_function(cr):
    cr.execute("""
        CREATE OR REPLACE FUNCTION %s(text) RETURNS text
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
        AS $$ SELECT %s $$
    """ % (SQL_FUNCTION, _sql_expression('$1')))


class TranslitFold(models.AbstractModel):
    _name = 'translit.fold'
    _description = 'Cyrillic/Latin search fold'

    def init(self):
        # runs on every install/update of the module: keeps the SQL function in
        # sync with fold() and rebuilds the trigram indexes on top of it
        create_sql_function(self.env.cr)
        self._rebuild_trigram_indexes()

    def _rebuild_trigram_indexes(self):
        """Recreate every trigram index so that it matches the folded ``ilike`` expression.

        Odoo only rebuilds an index when its access method changed, so indexes
        created before this module was installed (or with an older fold) would
        stay without ``translit_fold`` and never be used by folded searches.  They
        are dropped here and recreated through the registry's own logic, with
        the fold wrapper switched on for the duration of the rebuild.
        """
        from odoo.modules.db import FunctionStatus  # noqa: PLC0415
        registry, cr = self.env.registry, self.env.cr
        if not registry.has_trigram or registry.has_unaccent != FunctionStatus.INDEXABLE:
            # check_indexes only wraps the column (and therefore folds it) when
            # an immutable unaccent exists; without it there is nothing to gain
            return
        # only the indexes the registry itself manages (name = make_index_name);
        # trigram indexes created by hand in some core modules are left alone
        model_names, managed = [], {}
        for name, Model in registry.models.items():
            if not Model._auto or Model._abstract:
                continue
            fields = [f for f in Model._fields.values() if f.index == 'trigram']
            if fields:
                model_names.append(name)
                managed.update({make_index_name(Model._table, f.name): Model._table for f in fields})
        cr.execute("""
            SELECT indexname FROM pg_indexes
            WHERE schemaname = current_schema AND indexdef LIKE '%gin_trgm_ops%'
        """)
        indexes = [(row[0], managed[row[0]]) for row in cr.fetchall() if row[0] in managed]
        for indexname, tablename in indexes:
            drop_index(cr, indexname, tablename)
        added = MODULE not in registry._init_modules
        if added:
            registry._init_modules.add(MODULE)  # activates the fold in registry.unaccent
        try:
            registry.check_indexes(cr, model_names)
        finally:
            if added:
                registry._init_modules.discard(MODULE)
        _logger.info("Rebuilt %s trigram index(es) with %s", len(indexes), SQL_FUNCTION)


# ----------------------------------------------------------------------
# registry hook
# ----------------------------------------------------------------------
def _fold_sql(x):
    if isinstance(x, SQL):
        return SQL("%s(%s)" % (SQL_FUNCTION, '%s'), x)
    if isinstance(x, psycopg2.sql.Composable):
        return psycopg2.sql.SQL(SQL_FUNCTION + '({})').format(x)
    return '%s(%s)' % (SQL_FUNCTION, x)


def post_load():
    """Wrap ``Registry.unaccent`` / ``Registry.unaccent_python`` with the fold.

    They are plain instance attributes set in ``Registry.init``; replacing them
    with data descriptors on the class works whether the registry was built
    before or after this module was imported, and the fold only applies in
    databases where the module is installed.
    """
    # 18.0: odoo/modules/registry.py:74 (odoo.orm.registry from 19.0)
    from odoo.modules.registry import Registry  # noqa: PLC0415

    if getattr(Registry, '_translit_fold_patched', False):
        return

    def descriptor(name, wrap):
        def getter(registry):
            base = registry.__dict__.get(name)
            if base is None:
                raise AttributeError(name)
            if MODULE not in registry._init_modules:
                return base
            # fold first: unaccent would otherwise strip the breve/diaeresis of
            # ё/й/ў (PostgreSQL unaccent.rules and NFKD alike) before the fold
            # sees them, giving 'elka' for 'Ёлка' but 'iolka' for 'yolka'
            return lambda x: base(wrap(x))

        def setter(registry, value):
            registry.__dict__[name] = value

        setattr(Registry, name, property(getter, setter))

    descriptor('unaccent', _fold_sql)
    descriptor('unaccent_python', fold)
    Registry._translit_fold_patched = True
    _logger.info("Cyrillic/Latin search fold installed on Registry.unaccent")


def uninstall_hook(env):
    # CASCADE: trigram indexes created while the module was installed use the
    # function in their expression; they are recreated by check_indexes on the
    # next update of the model's module
    env.cr.execute("DROP FUNCTION IF EXISTS %s(text) CASCADE" % SQL_FUNCTION)

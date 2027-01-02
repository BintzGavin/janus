"""Declarative SQLite mapping with opt-in fully owned scoped membership."""
import hashlib
import json
import re
if __package__:
    from .janus_sqlite_projection import SQLiteProjectionStore
    from .janus_document import check, num, raw
else:
    from janus_sqlite_projection import SQLiteProjectionStore
    from janus_document import check, num, raw

MAX_ROWS = 10000
MAX_FIELDS = 32
MAX_COLLECTIONS = 8
SAFE = 2**53 - 1
_NO_GROUPS = object()
_NO_PARTITIONS = object()


def _name(x):
    return type(x) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}', x) is not None


def _text(x):
    if type(x) is not str:
        return False
    try:
        x.encode('utf-8')
        return True
    except UnicodeEncodeError:
        return False


def _integer(x):
    return type(x) is int and abs(x) <= SAFE


def _scalar(x):
    return x is None or _integer(x) or _text(x)


def _key(x):
    return _integer(x) or _text(x) and bool(x) and '\0' not in x


def _exact(x, keys):
    return type(x) is dict and set(x) == set(keys)


def _quote(x):
    # Only previously validated ASCII identifiers reach this function.
    return '"' + x + '"'


def _same(a, b):
    return type(a) is type(b) and a == b


class SQLiteTableProjectionStore(SQLiteProjectionStore):
    """Trusted ordinary main-schema tables with fixed or explicitly owned membership.

    Mapping keys intentionally match the Node options and fingerprint schema.
    The application owns the connection, schema, resource scope and durability.
    """
    def __init__(self, db, *, resource, revision, collections, groups=_NO_GROUPS, partitioned_tables=_NO_PARTITIONS):
        check(not db.in_transaction, 'use an idle application SQLite connection')
        check(_exact(revision, ('table', 'keyColumn', 'key', 'column'))
              and all(_name(revision[k]) for k in ('table', 'keyColumn', 'column'))
              and revision['keyColumn'] != revision['column']
              and _key(revision['key']), 'invalid revision row mapping')
        check(type(collections) is dict and 1 <= len(collections) <= MAX_COLLECTIONS
              and all(_name(n) and n not in ('revision', 'constructor', 'prototype') for n in collections),
              'invalid collection mappings')
        # Group existing collections under one logical draft field. The SQL
        # mapping order and each collection's write permissions are unchanged.
        group_names, members = {}, {}
        if groups is not _NO_GROUPS:
            check(type(groups) is dict and 1 <= len(groups) <= MAX_COLLECTIONS,
                  'invalid projection groups')
            for g, fields in groups.items():
                check(_name(g) and g not in ('revision', 'constructor', 'prototype') and g not in collections
                      and type(fields) is list and 2 <= len(fields) <= MAX_COLLECTIONS
                      and all(type(f) is str and f in collections and f not in members for f in fields)
                      and len(set(fields)) == len(fields), 'invalid projection group')
                group_names[g] = sorted(fields)
                for f in fields:
                    members[f] = g
        state_fields = ['revision', *(f for f in collections if f not in members), *group_names]
        def section(state, field):
            return state[members[field]] if field in members else state
        rv = dict(revision)

        def query(sql, args=()):
            cursor = db.cursor()
            try:
                cursor.row_factory = None
                return cursor.execute(sql, args).fetchall()
            finally:
                cursor.close()

        def update(sql, args):
            cursor = db.execute(sql, args)
            try:
                check(cursor.rowcount == 1, 'projection write did not affect exactly one row')
            finally:
                cursor.close()

        tables = dict(query("SELECT name,type FROM pragma_table_list WHERE schema='main'"))
        used, partitions = set(), {}
        declared = [] if partitioned_tables is _NO_PARTITIONS else partitioned_tables
        check(type(declared) is list and len(declared) <= MAX_COLLECTIONS and all(_name(t) for t in declared)
              and len(set(declared)) == len(declared) and (partitioned_tables is _NO_PARTITIONS or bool(declared)), 'invalid partitioned tables')
        shared = set(declared)
        check(rv['table'] not in shared, 'revision table cannot be partitioned')

        def view_definition(view):
            rows = query("SELECT sql FROM main.sqlite_schema WHERE type='view' AND name COLLATE BINARY = ? LIMIT 2", (view,))
            check(len(rows) == 1 and _text(rows[0][0]), 'invalid main view definition')
            return hashlib.sha256(rows[0][0].encode('utf-8')).hexdigest()

        def owned_definition(table, scope, key, cols):
            check(query("PRAGMA foreign_keys") == [(1,)], "owned membership requires foreign_keys ON")
            row = query("SELECT sql FROM main.sqlite_schema WHERE type='table' AND name COLLATE BINARY=? LIMIT 2", (table,))
            flags = query("SELECT wr,strict FROM pragma_table_list WHERE schema='main' AND name COLLATE BINARY=?", (table,))
            info = query('PRAGMA main.table_xinfo(' + _quote(table) + ')')
            check(len(row) == 1 and _text(row[0][0]) and flags == [(1, 1)]
                  and {r[1] for r in info} == {scope, *cols}
                  and all(r[6] == 0 and r[2].upper() in ('INTEGER', 'TEXT') for r in info)
                  and {r[1] for r in info if r[5]} == {scope, key},
                  'owned membership requires complete STRICT WITHOUT ROWID scope/key table')
            for schema in ('main', 'temp'):
                check(not query("SELECT 1 FROM " + schema + ".sqlite_schema WHERE type='trigger' AND tbl_name COLLATE NOCASE=?", (table,)),
                      'owned membership table must have no triggers')
            return hashlib.sha256(row[0][0].encode('utf-8')).hexdigest()

        def verify_fields(table, cols, kind='table', repeat=False):
            check(_name(table) and not table.lower().startswith('sqlite_')
                  and table.lower() != 'janus_projection_journal'
                  and tables.get(table) == kind and (table.lower() not in used or repeat),
                  'expected distinct main view' if kind == 'view' else 'expected distinct ordinary main tables')
            used.add(table.lower())
            actual = {r[1] for r in query('PRAGMA main.table_xinfo(' + _quote(table) + ')') if r[6] == 0}
            check(all(_name(c) and c in actual for c in cols) and len(set(cols)) == len(cols),
                  'invalid projection columns')

        verify_fields(rv['table'], [rv['keyColumn'], rv['column']])
        rev_where = ' WHERE ' + _quote(rv['keyColumn']) + ' COLLATE BINARY = ?'
        rev_table = 'main.' + _quote(rv['table'])
        rev_read = 'SELECT ' + _quote(rv['keyColumn']) + ',' + _quote(rv['column']) + ' FROM ' + rev_table + rev_where + ' LIMIT 2'
        rev_write = 'UPDATE OR ABORT ' + rev_table + ' SET ' + _quote(rv['column']) + '=?' + rev_where
        mappings = []
        for field, c in collections.items():
            view = _exact(c, ('view', 'scopeColumn', 'scopeValue', 'keyColumn', 'fields', 'writable'))
            owned = _exact(c, ('table', 'scopeColumn', 'scopeValue', 'keyColumn', 'fields', 'writable', 'membership'))
            check((view or owned and c['membership'] == 'owned' or _exact(c, ('table', 'scopeColumn', 'scopeValue', 'keyColumn', 'fields', 'writable')))
                  and all(_name(c[k]) for k in ('view' if view else 'table', 'scopeColumn', 'keyColumn'))
                  and _key(c['scopeValue']) and type(c['fields']) is list
                  and 1 <= len(c['fields']) <= MAX_FIELDS
                  and all(_name(f) for f in c['fields']) and c['keyColumn'] in c['fields']
                  and type(c['writable']) is list and all(_name(f) for f in c['writable'])
                  and len(set(c['writable'])) == len(c['writable'])
                  and all(f != c['keyColumn'] and f in c['fields'] for f in c['writable']),
                  'invalid scoped collection mapping')
            m = {**c, 'field': field, 'fields': list(c['fields']), 'writable': list(c['writable'])}
            check(not view or not m['writable'], 'view collections are read-only')
            source = m['view'] if view else m['table']
            if source in shared:
                check(not view and not owned, 'partitioned tables require fixed ordinary membership')
                contract = raw(dict(scope=m['scopeColumn'], key=m['keyColumn'], fields=sorted(m['fields']), writable=sorted(m['writable'])))
                p = partitions.get(source)
                if p is not None:
                    check(p['contract'] == contract and raw(m['scopeValue']) not in p['scopes'], 'partitioned scope overlaps or mapping differs')
                else:
                    check(source.lower() not in used, 'partitioned table overlaps another mapping')
                definition = owned_definition(source, m['scopeColumn'], m['keyColumn'], m['fields'])
                scope_type = next((r[2].upper() for r in query('PRAGMA main.table_xinfo(' + _quote(source) + ')') if r[1] == m['scopeColumn']), None)
                check(scope_type == ('TEXT' if type(m['scopeValue']) is str else 'INTEGER'), 'partitioned scope has wrong SQLite type')
                m['partitionedDefinition'] = definition
                if p is not None:
                    check(p['definition'] == definition, 'partitioned table definition changed')
                    p['scopes'].add(raw(m['scopeValue']))
                else:
                    partitions[source] = dict(contract=contract, definition=definition, scopes={raw(m['scopeValue'])})
                verify_fields(source, [m['scopeColumn'], *m['fields']], 'table', p is not None)
            else:
                verify_fields(source, [m['scopeColumn'], *m['fields']], 'view' if view else 'table')
            if view:
                m['viewDefinition'] = view_definition(source)
            if owned:
                m['ownedDefinition'] = owned_definition(source, m['scopeColumn'], m['keyColumn'], m['fields'])
            table = 'main.' + _quote(source)
            where = ' WHERE ' + _quote(m['scopeColumn']) + ' COLLATE BINARY = ?'
            m['read'] = ('SELECT ' + ','.join(map(_quote, m['fields'])) + ',' + _quote(m['scopeColumn'])
                         + ' FROM ' + table + where + ' ORDER BY ' + _quote(m['keyColumn'])
                         + ' COLLATE BINARY LIMIT ' + str(MAX_ROWS + 1))
            m['write'] = ('UPDATE OR ABORT ' + table + ' SET ' + ','.join(_quote(f) + '=?' for f in m['writable'])
                          + where + ' AND ' + _quote(m['keyColumn']) + ' COLLATE BINARY = ?') if m['writable'] else None
            if owned:
                columns = [m['scopeColumn'], *m['fields']]
                m['insert'] = ('INSERT OR ABORT INTO ' + table + '(' + ','.join(map(_quote, columns)) + ') VALUES (' + ','.join('?' for _ in columns) + ')')
                m['delete'] = 'DELETE FROM ' + table + where + ' AND ' + _quote(m['keyColumn']) + ' COLLATE BINARY = ?'
            mappings.append(m)

        check(all(len(partitions.get(t, {}).get('scopes', ())) >= 2 for t in declared), 'partitioned table needs at least two distinct scopes')

        def read_state(_db):
            rev = query(rev_read, (rv['key'],))
            check(len(rev) == 1 and _same(rev[0][0], rv['key']) and num(rev[0][1]), 'invalid revision row')
            state = {'revision': rev[0][1], **{g: {} for g in group_names}}
            count = 0
            for m in mappings:
                if 'view' in m:
                    check(view_definition(m['view']) == m['viewDefinition'], 'projection view definition changed')
                if 'ownedDefinition' in m:
                    check(owned_definition(m['table'], m['scopeColumn'], m['keyColumn'], m['fields']) == m['ownedDefinition'],
                          'owned membership table definition changed')
                if 'partitionedDefinition' in m:
                    check(owned_definition(m['table'], m['scopeColumn'], m['keyColumn'], m['fields']) == m['partitionedDefinition'],
                          'partitioned table definition changed')
                rows = query(m['read'], (m['scopeValue'],))
                count += len(rows)
                check(count <= MAX_ROWS, 'projection row limit exceeded')
                keys, projected = set(), []
                for row in rows:
                    data = dict(zip(m['fields'], row[:-1]))
                    key = data[m['keyColumn']]
                    check(_same(row[-1], m['scopeValue']) and _key(key)
                          and all(_scalar(v) for v in data.values()), 'invalid projected row')
                    k = raw(key)
                    check(k not in keys, 'duplicate collection key')
                    keys.add(k)
                    projected.append(data)
                section(state, m['field'])[m['field']] = projected
            return state

        def write_state(_db, next, prior):
            check(_exact(next, state_fields) and num(next['revision'])
                  and all(_exact(next[g], fields) for g, fields in group_names.items()),
                  'invalid projection state shape')
            pending = []
            for m in mappings:
                a, b = section(prior, m['field'])[m['field']], section(next, m['field'])[m['field']]
                if 'ownedDefinition' in m:
                    check(type(b) is list and len(b) <= MAX_ROWS, 'invalid owned membership list')
                    olds = {raw(row[m['keyColumn']]): row for row in a}
                    news = {}
                    for row in b:
                        check(_exact(row, m['fields']) and all(_scalar(v) for v in row.values()) and _key(row[m['keyColumn']]),
                              'invalid owned membership row')
                        k = raw(row[m['keyColumn']])
                        check(k not in news, 'duplicate collection key')
                        news[k] = row
                    for k, old in olds.items():
                        if k not in news:
                            pending.append((m['delete'], (m['scopeValue'], old[m['keyColumn']])))
                        else:
                            row = news[k]
                            check(all(f in m['writable'] or _same(row[f], old[f]) for f in m['fields']),
                                  'collection key or read-only field changed')
                            if any(not _same(row[f], old[f]) for f in m['writable']):
                                pending.append((m['write'], [*(row[f] for f in m['writable']), m['scopeValue'], row[m['keyColumn']]]))
                    for k, row in news.items():
                        if k not in olds:
                            pending.append((m['insert'], [m['scopeValue'], *(row[f] for f in m['fields'])]))
                    continue
                check(type(b) is list and len(a) == len(b), 'collection membership changed')
                for old, row in zip(a, b):
                    check(_exact(row, m['fields']) and all(_scalar(v) for v in row.values())
                          and _same(row[m['keyColumn']], old[m['keyColumn']])
                          and all(f in m['writable'] or _same(row[f], old[f]) for f in m['fields']),
                          'collection key or read-only field changed')
                    if any(not _same(row[f], old[f]) for f in m['writable']):
                        pending.append((m['write'], [*(row[f] for f in m['writable']), m['scopeValue'], row[m['keyColumn']]]))
            before = db.total_changes
            for sql, args in pending:
                update(sql, args)
            update(rev_write, (next['revision'], rv['key']))
            check(db.total_changes - before == len(pending) + 1, 'unexpected projection side-effect rows')

        descriptor = dict(resource=resource, revision=rv, **({'groups': group_names} if group_names else {}), collections=[
            {**{k: m[k] for k in ('field', 'scopeColumn', 'scopeValue', 'keyColumn')},
             **({'view': m['view'], 'viewDefinition': m['viewDefinition']} if 'view' in m else {'table': m['table']}),
             **({'membership': 'owned', 'ownedDefinition': m['ownedDefinition']} if 'ownedDefinition' in m else {}),
             **({'partitionedDefinition': m['partitionedDefinition']} if 'partitionedDefinition' in m else {}),
             'fields': sorted(m['fields']), 'writable': sorted(m['writable'])}
            for m in mappings])
        self._fingerprint = hashlib.sha256(raw(descriptor)).hexdigest()
        super().__init__(db, resource=resource, read_state=read_state, write_state=write_state)

    def _binding(self):
        return {'schema': 'janus.sqlite-table-projection/1', 'fingerprint': self._fingerprint}

    def _verify(self, pair):
        check(type(pair) is dict and pair.get('resource') == self.resource, 'projection resource mismatch')
        if pair.get('journal') is None:
            check('journal' in pair and 'meta' not in pair, 'invalid projection enrollment')
        else:
            check(type(pair['journal']) is str and type(pair.get('meta')) is dict
                  and json.loads(pair['journal']).get('tableProjection') == self._binding()
                  and pair['meta'].get('tableProjection') == self._binding(), 'projection mapping identity mismatch')
        return pair

    def read(self):
        return {**self._verify(super().read()), 'mappingFingerprint': self._fingerprint}

    def commit(self, prior, next):
        check(type(prior) is dict and prior.get('mappingFingerprint') == self._fingerprint,
              'projection mapping identity mismatch')
        self._verify(prior)
        check(type(next) is dict and type(next.get('meta')) is dict
              and ('tableProjection' not in next['meta'] or next['meta']['tableProjection'] == self._binding()),
              'projection mapping identity mismatch')
        return super().commit(prior, {**next, 'meta': {**next['meta'], 'tableProjection': self._binding()}})


class AsyncSQLiteTableProjectionStore(SQLiteTableProjectionStore):
    """Awaitable wrapper; sqlite3 calls still block on the caller's thread."""
    async def read(self):
        return super().read()

    async def commit(self, prior, next):
        return super().commit(prior, next)

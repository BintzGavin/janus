"""Normalized application-owned SQLite state and interoperable Janus journal."""
import json
if __package__:
    from .janus_document import check, num, raw, sync
else:
    from janus_document import check, num, raw, sync


def _state_text(state):
    check(type(state) is dict and num(state.get('revision')) and '_janus' not in state,
          'invalid projected application state')
    return raw(state)


def _invalid_constant(value):
    raise ValueError('invalid projection journal JSON constant')


class SQLiteProjectionStore:
    """An idle caller-owned sqlite3 connection; trusted synchronous mappers."""
    _text_identity = False
    def __init__(self, db, *, resource, read_state, write_state):
        # Match JavaScript's well-formed UTF-16 string and length boundary.
        check(type(resource) is str and '\0' not in resource and
              1 <= len(resource.encode('utf-16-le')) // 2 <= 128,
              'invalid projection resource')
        check(callable(read_state) and callable(write_state),
              'expected trusted projection callbacks')
        self.db, self.resource = db, resource
        self._read_state, self._write_state = read_state, write_state

    def _idle(self):
        check(not self.db.in_transaction, 'use an idle application SQLite connection')

    def _active(self):
        check(self.db.in_transaction, 'projection callback must retain the transaction')

    def _rows(self):
        # The application's row_factory remains untouched; this cursor needs
        # only the exact SQLite TEXT value, independent of application mapping.
        cursor = self.db.cursor()
        try:
            cursor.row_factory = None
            return cursor.execute(
                'SELECT body FROM main.janus_projection_journal '
                'WHERE resource COLLATE BINARY = ? LIMIT 2', (self.resource,)).fetchall()
        finally:
            cursor.close()

    def _snapshot(self):
        self._active()
        before = self.db.total_changes
        rows = self._rows()
        check(len(rows) <= 1 and (not rows or type(rows[0][0]) is str),
              'invalid projection journal row')
        journal = rows[0][0] if rows else None
        projected = sync(self._read_state(self.db))
        if self._text_identity:
            check(type(projected) is dict and type(projected.get('identity')) is str, 'invalid projection text identity')
        state = json.loads(_state_text(projected['state'] if self._text_identity else projected))
        self._active()
        check(self.db.total_changes == before, 'projection read must not write')
        pair = dict(state=state, resource=self.resource, journal=journal)
        if self._text_identity:pair['projectionIdentity'] = projected['identity']
        if journal is not None:
            meta = json.loads(journal, parse_constant=_invalid_constant)
            check(type(meta) is dict, 'invalid projection journal')
            pair['meta'] = meta
        return pair

    def _rollback(self):
        if self.db.in_transaction:
            self.db.execute('ROLLBACK').close()

    def read(self):
        self._idle()
        self.db.execute('BEGIN').close()
        try:
            pair = self._snapshot()
            self.db.execute('ROLLBACK').close()
            return pair
        except BaseException:
            self._rollback()
            raise

    def commit(self, prior, next):
        self._idle()
        check(type(prior) is dict and prior.get('resource') == self.resource and
              'journal' in prior and (prior['journal'] is None or type(prior['journal']) is str) and
              type(next) is dict and type(next.get('meta')) is dict,
              'invalid projection replacement')
        if self._text_identity:check(type(prior.get('projectionIdentity')) is str, 'invalid projection text identity')
        old_state, new_state = _state_text(prior['state']), _state_text(next['state'])
        body = json.dumps(next['meta'], ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        self.db.execute('BEGIN IMMEDIATE').close()
        try:
            now = self._snapshot()
            if now['journal'] != prior['journal'] or _state_text(now['state']) != old_state or (self._text_identity and now['projectionIdentity'] != prior['projectionIdentity']):
                self.db.execute('ROLLBACK').close()
                return False
            final_identity = now.get('projectionIdentity')
            if new_state != old_state:
                check(next['state']['revision'] == now['state']['revision'] + 1,
                      'expected exactly one projection revision')
                check(sync(self._write_state(self.db, json.loads(new_state), json.loads(old_state))) is None,
                      'projection write must be synchronous and return nothing')
                mapped = self._snapshot()
                check(_state_text(mapped['state']) == new_state and mapped['journal'] == now['journal'],
                      'projection mapper did not produce exactly the requested state')
                final_identity = mapped.get('projectionIdentity')
            before = self.db.total_changes
            if now['journal'] is None:
                cursor = self.db.execute(
                    'INSERT OR ABORT INTO main.janus_projection_journal(resource,body) VALUES (?,?)',
                    (self.resource, body))
            else:
                cursor = self.db.execute(
                    'UPDATE OR ABORT main.janus_projection_journal SET body=? '
                    'WHERE resource COLLATE BINARY = ? AND body COLLATE BINARY = ?',
                    (body, self.resource, now['journal']))
            try:
                check(cursor.rowcount == 1 and self.db.total_changes - before == 1,
                      'projection journal write must change exactly one row')
            finally:
                cursor.close()
            final = self._snapshot()
            check(final['journal'] == body and _state_text(final['state']) == new_state and (not self._text_identity or final['projectionIdentity'] == final_identity),
                  'projection write changed unexpectedly')
            self.db.execute('COMMIT').close()
            return True
        except BaseException:
            # Do not retry; the caller must recover an uncertain publication.
            self._rollback()
            raise


class _SQLiteTextIdentityProjectionStore(SQLiteProjectionStore):
    """Internal identity-aware adapter for the exact JSON column."""
    _text_identity = True


class AsyncSQLiteProjectionStore(SQLiteProjectionStore):
    """Awaitable adapter for AsyncDocumentProvider; sqlite3 I/O is blocking."""
    async def read(self):
        return super().read()

    async def commit(self, prior, next):
        return super().commit(prior, next)

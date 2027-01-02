"""Existing SQLite JSON TEXT columns with the shared Node projection journal."""
import hashlib
import json
import math
import re
if __package__:
    from .janus_document import check, num, raw
    from .janus_sqlite_projection import _SQLiteTextIdentityProjectionStore
else:
    from janus_document import check, num, raw
    from janus_sqlite_projection import _SQLiteTextIdentityProjectionStore

_LIMIT=1024*1024
_MAX=2**53-1
def _name(s): return type(s) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}',s) is not None
def _quote(s): return '"'+s+'"'
def _wellformed(s):
    if type(s) is not str:return False
    try:s.encode('utf-8');return True
    except UnicodeEncodeError:return False
def _key(v):
    return type(v) is int and abs(v)<=_MAX or _wellformed(v) and '\0' not in v and len(v.encode('utf-8'))<=4096
def _hash(s):return hashlib.sha256(s).hexdigest()
def _unique(pairs):
    out={}
    for k,v in pairs:
        check(k not in out,'duplicate storage JSON key')
        out[k]=v
    return out
def _constant(_):raise ValueError('invalid storage JSON number')
def _integer(s):
    check(s!='-0','invalid storage JSON number')
    n=int(s);check(abs(n)<=_MAX,'invalid or unsafe storage JSON number');return n
def _decimal(s):
    n=float(s)
    check(math.isfinite(n) and not (n==0 and math.copysign(1,n)<0) and n.is_integer() and abs(n)<=_MAX,'invalid or unsafe storage JSON number')
    return int(n)

class SQLiteJSONColumnStore(_SQLiteTextIdentityProjectionStore):
    """Trusted idle sqlite3 connection, exact composite INTEGER/TEXT keys."""
    def __init__(self,db,*,resource,table,keys,column):
        check(not db.in_transaction,'use an idle application SQLite connection')
        check(_name(table) and not table.lower().startswith('sqlite_') and table.lower()!='janus_projection_journal' and _name(column) and type(keys) is dict,'invalid JSON column mapping')
        check(1<=len(keys)<=8 and all(_name(c) and c.lower()!=column.lower() and _key(v) for c,v in keys.items()) and len({c.lower() for c in keys})==len(keys),'invalid JSON column key mapping')
        cols=sorted(keys);values=tuple(keys[c] for c in cols)
        def query(sql,args=()):
            cursor=db.cursor()
            try:
                cursor.row_factory=None
                return cursor.execute(sql,args).fetchall()
            finally:cursor.close()
        def definition():
            rows=query("SELECT sql FROM main.sqlite_schema WHERE type='table' AND name COLLATE BINARY=? LIMIT 2",(table,))
            kind=query("SELECT type FROM pragma_table_list WHERE schema='main' AND name COLLATE BINARY=?",(table,))
            check(len(rows)==1 and _wellformed(rows[0][0]) and kind==[('table',)],'expected ordinary main table')
            check(all(not query("SELECT 1 FROM "+s+".sqlite_schema WHERE type='trigger' AND tbl_name COLLATE NOCASE=?",(table,)) for s in ('main','temp')),'JSON column table must have no triggers')
            check(query("PRAGMA main.encoding")==[('UTF-8',)],'JSON column projection requires UTF-8 database encoding')
            return _hash(rows[0][0].encode('utf-8'))
        pinned=definition()
        actual={r[1] for r in query('PRAGMA main.table_xinfo('+_quote(table)+')') if r[6]==0}
        check(column in actual and all(c in actual for c in cols),'invalid JSON column table fields')
        table_sql='main.'+_quote(table);body=_quote(column)
        where=' AND '.join(_quote(c)+' COLLATE BINARY = ?' for c in cols)
        selected=','.join(_quote(c)+',typeof('+_quote(c)+')' for c in cols)
        read_sql='SELECT '+selected+',typeof('+body+'),CASE WHEN length(CAST('+body+' AS BLOB))<='+str(_LIMIT)+' THEN CAST('+body+' AS BLOB) ELSE NULL END FROM '+table_sql+' WHERE '+where+' LIMIT 2'
        write_sql='UPDATE OR ABORT '+table_sql+' SET '+body+'=? WHERE '+where+' AND typeof('+body+")='text' AND CAST("+body+' AS BLOB)=?'
        def row(_db):
            check(definition()==pinned,'JSON column table definition changed')
            rows=query(read_sql,values)
            check(len(rows)==1 and all(type(rows[0][2*i]) is type(v) and rows[0][2*i]==v and rows[0][2*i+1]==('integer' if type(v) is int else 'text') for i,v in enumerate(values)),'expected exactly one typed JSON column row')
            kind,blob=rows[0][-2:]
            check(kind=='text' and type(blob) is bytes and len(blob)<=_LIMIT,'expected bounded JSON TEXT column')
            text=blob.decode('utf-8','strict')
            state=json.loads(text,object_pairs_hook=_unique,parse_constant=_constant,parse_int=_integer,parse_float=_decimal)
            check(type(state) is dict and num(state.get('revision')) and '_janus' not in state,'invalid JSON column application state')
            raw(state)
            return {'state':state,'identity':text}
        def write_state(_db,next_state,_prior_state):
            old=row(db);text=json.dumps(next_state,ensure_ascii=False,allow_nan=False,separators=(',',':'))
            check(len(text.encode('utf-8'))<=_LIMIT,'JSON column size limit exceeded')
            before=db.total_changes
            cursor=db.execute(write_sql,(text,*values,old['identity'].encode('utf-8')))
            try:check(cursor.rowcount==1 and db.total_changes-before==1,'JSON column update changed unexpected rows')
            finally:cursor.close()
            after=row(db)
            check(after['identity']==text and raw(after['state'])==raw(next_state),'JSON column update changed unexpectedly')
        super().__init__(db,resource=resource,read_state=row,write_state=write_state)
        self._binding={'schema':'janus.sqlite-json-column/1','fingerprint':_hash(raw({'resource':resource,'table':table,'column':column,'keys':dict(zip(cols,values)),'tableDefinition':pinned}))}
    def _matches(self,m):
        return type(m) is dict and m==self._binding
    def _verify(self,pair):
        check(type(pair) is dict and pair.get('resource')==self.resource and type(pair.get('projectionIdentity')) is str,'JSON column resource mismatch')
        if pair.get('journal') is None:
            check('journal' in pair and 'meta' not in pair,'invalid JSON column enrollment')
        else:
            check(type(pair['journal']) is str and self._matches(json.loads(pair['journal']).get('jsonColumnProjection')) and type(pair.get('meta')) is dict and self._matches(pair['meta'].get('jsonColumnProjection')),'JSON column mapping identity mismatch')
        return pair
    def read(self):
        return {**self._verify(super().read()),'mappingFingerprint':self._binding['fingerprint']}
    def commit(self,prior,next):
        check(type(prior) is dict and prior.get('mappingFingerprint')==self._binding['fingerprint'],'JSON column mapping identity mismatch')
        self._verify(prior)
        check(type(next) is dict and type(next.get('meta')) is dict and ('jsonColumnProjection' not in next['meta'] or self._matches(next['meta']['jsonColumnProjection'])),'JSON column mapping identity mismatch')
        return super().commit(prior,{**next,'meta':{**next['meta'],'jsonColumnProjection':dict(self._binding)}})

class AsyncSQLiteJSONColumnStore(SQLiteJSONColumnStore):
    """Awaitable adapter; caller-owned sqlite3 I/O is still blocking."""
    async def read(self):return super().read()
    async def commit(self,prior,next):return super().commit(prior,next)

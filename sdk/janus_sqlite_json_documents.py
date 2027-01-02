"""Existing SQLite JSON documents and external revision, compatible with Node."""
import hashlib
import json
import re
if __package__:
    from .janus_document import check, num, raw
    from .janus_sqlite_projection import _SQLiteTextIdentityProjectionStore
else:
    from janus_document import check, num, raw
    from janus_sqlite_projection import _SQLiteTextIdentityProjectionStore

_LIMIT=1024*1024
_MAX=2**53-1
_RESERVED={'revision','constructor','prototype','_janus'}
def _name(s):
    return type(s) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}',s) is not None
def _quote(s):return '"'+s+'"'
def _wellformed(s):
    if type(s) is not str:return False
    try:s.encode('utf-8');return True
    except UnicodeEncodeError:return False
def _key(v):
    return type(v) is int and abs(v)<=_MAX or _wellformed(v) and '\0' not in v and len(v.encode('utf-8'))<=4096
def _hash(s):return hashlib.sha256(s).hexdigest()
def _exact(v,keys):return type(v) is dict and set(v)==set(keys)
def _document(v):return type(v) in (dict,list)
def _text(v):return json.dumps(v,ensure_ascii=False,allow_nan=False,separators=(',',':'))
def _unique(pairs):
    out={}
    for k,v in pairs:
        check(k not in out,'duplicate storage JSON key')
        out[k]=v
    return out
def _constant(_):raise ValueError('invalid storage JSON number')

def _exact_integer(token):
    """The original decimal must be mathematically integral, not rounded.
    json.loads supplies valid numeric lexemes. Never expand huge exponents
    or convert unbounded digit strings to Python integers."""
    negative=token.startswith('-')
    original=token[1:] if negative else token
    mantissa,sep,exp=original.lower().partition('e')
    whole,dot,fraction=mantissa.partition('.')
    digits=(whole+fraction).lstrip('0')
    if not digits:
        check(not negative,'JSON document number is not an exact safe integer')
        return 0
    significant=digits.rstrip('0')
    shift=len(digits)-len(significant)-len(fraction)
    if sep:
        neg_exp=exp.startswith('-')
        exp=exp.lstrip('+-').lstrip('0')
        # Any exponent exceeding the total bounded input size is decisive.
        n=_LIMIT+32 if len(exp)>7 else min(_LIMIT+32,int(exp or '0'))
        shift+= -n if neg_exp else n
    check(0<=shift and len(significant)+shift<=16,'JSON document number is not an exact safe integer')
    value=int(significant+'0'*shift)
    check(value<=_MAX,'JSON document number is not an exact safe integer')
    return -value if negative else value

class SQLiteJSONDocumentProjectionStore(_SQLiteTextIdentityProjectionStore):
    """Trusted idle SQLite connection; one named logical group and journal."""
    def __init__(self,db,*,resource,revision,group,documents):
        check(not db.in_transaction,'use an idle application SQLite connection')
        check(_name(group) and group not in _RESERVED and type(documents) is dict,'invalid JSON document group')
        check(2<=len(documents)<=8 and all(_name(k) and k not in _RESERVED for k in documents),'expected 2–8 named JSON documents')
        entries=sorted(documents.items())
        tables,targets={},set()
        def query(sql,args=()):
            cursor=db.cursor()
            try:
                cursor.row_factory=None
                return cursor.execute(sql,args).fetchall()
            finally:cursor.close()
        def definition(table):
            rows=query("SELECT sql FROM main.sqlite_schema WHERE type='table' AND name COLLATE BINARY=? LIMIT 2",(table,))
            kinds=query("SELECT type FROM pragma_table_list WHERE schema='main' AND name COLLATE BINARY=?",(table,))
            check(len(rows)==1 and _wellformed(rows[0][0]) and kinds==[('table',)],'expected ordinary main table')
            check(all(not query("SELECT 1 FROM "+s+".sqlite_schema WHERE type='trigger' AND tbl_name COLLATE NOCASE=?",(table,)) for s in ('main','temp')),'JSON document table must have no triggers')
            return _hash(rows[0][0].encode('utf-8'))
        def environment():
            check(query("PRAGMA main.encoding")==[('UTF-8',)],'JSON document projection requires UTF-8 database encoding')
            check(query("PRAGMA foreign_keys")==[(1,)],'JSON document projection requires foreign_keys ON')
        environment()
        def mapping(m,rev=False):
            check(_exact(m,('table','keys','column')) and _name(m['table']) and not m['table'].lower().startswith('sqlite_') and m['table'].lower()!='janus_projection_journal' and _name(m['column']) and type(m['keys']) is dict,'invalid JSON document mapping')
            table,column,keys=m['table'],m['column'],m['keys']
            check(1<=len(keys)<=8 and all(_name(c) and c.lower()!=column.lower() and _key(v) for c,v in keys.items()) and len({c.lower() for c in keys})==len(keys),'invalid JSON document key mapping')
            cols=sorted(keys);values=tuple(keys[c] for c in cols);keys=dict(zip(cols,values))
            pinned=definition(table);lower=table.lower()
            if lower in tables:
                check(tables[lower]==(table,pinned,cols),'repeated JSON document table requires exact same key columns')
            else:tables[lower]=(table,pinned,cols)
            actual={r[1] for r in query('PRAGMA main.table_xinfo('+_quote(table)+')') if r[6]==0}
            check(column in actual and all(c in actual for c in cols),'invalid JSON document table fields')
            canonical=dict(table=table,column=column,keys=keys,tableDefinition=pinned)
            target=raw([table,column,keys]);check(target not in targets,'duplicate JSON document target');targets.add(target)
            table_sql='main.'+_quote(table);body=_quote(column)
            where=' AND '.join(_quote(c)+' COLLATE BINARY = ?' for c in cols)
            selected=','.join(_quote(c)+',typeof('+_quote(c)+')' for c in cols)
            field=body if rev else 'CASE WHEN length(CAST('+body+' AS BLOB))<='+str(_LIMIT)+' THEN CAST('+body+' AS BLOB) ELSE NULL END'
            read='SELECT '+selected+',typeof('+body+'),'+field+' FROM '+table_sql+' WHERE '+where+' LIMIT 2'
            return dict(canonical=canonical,read=read,values=values,cols=cols,tableSQL=table_sql,where=where,body=body,rev=rev,rowIdentity=raw([table,keys]))
        rv=mapping(revision,True)
        mappings=[dict(field=field,**mapping(m)) for field,m in entries]
        def selected(m,kind):
            rows=query(m['read'],m['values'])
            check(len(rows)==1 and all(type(rows[0][2*i]) is type(v) and rows[0][2*i]==v and rows[0][2*i+1]==('integer' if type(v) is int else 'text') for i,v in enumerate(m['values'])),'expected exactly one typed JSON document row')
            check(rows[0][-2]==kind,'unexpected JSON document storage type')
            return rows[0][-1]
        def read_all(_db=None):
            environment()
            for table,pinned,_ in tables.values():
                check(definition(table)==pinned,'JSON document table definition changed')
            rev=selected(rv,'integer');check(num(rev),'invalid JSON document revision')
            docs,texts,size={},[],0
            for m in mappings:
                blob=selected(m,'text')
                check(type(blob) is bytes and len(blob)<=_LIMIT-size,'JSON document total text limit exceeded')
                size+=len(blob);text=blob.decode('utf-8','strict')
                value=json.loads(text,object_pairs_hook=_unique,parse_int=_exact_integer,parse_float=_exact_integer,parse_constant=_constant)
                check(_document(value),'expected JSON object or array')
                docs[m['field']]=value;texts.append(text)
            state={'revision':rev,group:docs};raw(state)
            return {'state':state,'texts':texts,'identity':_text(texts)}
        def validate_state(next_state):
            check(_exact(next_state,('revision',group)) and num(next_state['revision']) and _exact(next_state[group],[m['field'] for m in mappings]),'invalid JSON document projection shape')
            raw(next_state)
            check(all(_document(next_state[group][m['field']]) for m in mappings),'expected JSON object or array')
        self._validate_state=validate_state
        def write_state(_db,next_state,_prior_state):
            validate_state(next_state)
            old=read_all();texts=[old['texts'][i] if raw(old['state'][group][m['field']])==raw(next_state[group][m['field']]) else _text(next_state[group][m['field']]) for i,m in enumerate(mappings)]
            check(sum(len(t.encode('utf-8')) for t in texts)<=_LIMIT,'JSON document total text limit exceeded')
            pending={}
            def add(m,value,prior):
                pending.setdefault(m['rowIdentity'],[]).append((m,value,prior))
            for i,m in enumerate(mappings):
                if texts[i]!=old['texts'][i]:add(m,texts[i],old['texts'][i].encode('utf-8'))
            add(rv,next_state['revision'],old['state']['revision'])
            before=db.total_changes
            for items in pending.values():
                m=items[0][0]
                updates=','.join(x[0]['body']+'=?' for x in items)
                previous=' AND '.join('typeof('+x[0]['body']+")='integer' AND "+x[0]['body']+'=?' if x[0]['rev'] else 'typeof('+x[0]['body']+")='text' AND CAST("+x[0]['body']+' AS BLOB)=?' for x in items)
                sql='UPDATE OR ABORT '+m['tableSQL']+' SET '+updates+' WHERE '+m['where']+' AND '+previous
                cursor=db.execute(sql,(*[x[1] for x in items],*m['values'],*[x[2] for x in items]))
                try:check(cursor.rowcount==1,'JSON document write did not affect exactly one row')
                finally:cursor.close()
            check(db.total_changes-before==len(pending),'unexpected JSON document side-effect rows')
            after=read_all()
            check(after['identity']==_text(texts) and raw(after['state'])==raw(next_state),'JSON document update changed unexpectedly')
        super().__init__(db,resource=resource,read_state=read_all,write_state=write_state)
        self._binding={'schema':'janus.sqlite-json-document-projection/1','fingerprint':_hash(raw(dict(resource=resource,revision=rv['canonical'],group=group,documents={m['field']:m['canonical'] for m in mappings})))}
    def _matches(self,m):
        return type(m) is dict and m==self._binding
    def _verify(self,pair):
        check(type(pair) is dict and pair.get('resource')==self.resource and type(pair.get('projectionIdentity')) is str,'JSON document resource mismatch')
        if pair.get('journal') is None:
            check('journal' in pair and 'meta' not in pair,'invalid JSON document enrollment')
        else:
            check(type(pair['journal']) is str and self._matches(json.loads(pair['journal']).get('jsonDocumentProjection')) and type(pair.get('meta')) is dict and self._matches(pair['meta'].get('jsonDocumentProjection')),'JSON document mapping identity mismatch')
        return pair
    def read(self):
        return {**self._verify(super().read()),'mappingFingerprint':self._binding['fingerprint']}
    def commit(self,prior,next):
        check(type(prior) is dict and prior.get('mappingFingerprint')==self._binding['fingerprint'],'JSON document mapping identity mismatch')
        self._verify(prior)
        check(type(next) is dict and type(next.get('meta')) is dict and ('jsonDocumentProjection' not in next['meta'] or self._matches(next['meta']['jsonDocumentProjection'])),'JSON document mapping identity mismatch')
        self._validate_state(next.get('state'))
        return super().commit(prior,{**next,'meta':{**next['meta'],'jsonDocumentProjection':dict(self._binding)}})

class AsyncSQLiteJSONDocumentProjectionStore(SQLiteJSONDocumentProjectionStore):
    """Awaitable wrapper; sqlite3 I/O remains blocking on the caller thread."""
    async def read(self):return super().read()
    async def commit(self,prior,next):return super().commit(prior,next)

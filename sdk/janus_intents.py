"""Opt-in application-owned durable intent journal for registered Janus owners.
No scheduler, automatic approval, retry, target fallback or distributed transaction.
"""
from __future__ import annotations
import contextlib,json,os,pathlib,re,sqlite3,uuid
if __package__:
    from .janus import client
    from .janus_codec import _raw,_num,_check as require
    from .janus_stream import unique
else:
    from janus import client
    from janus_codec import _raw,_num,_check as require
    from janus_stream import unique

_TABLE='janus_client_intents'
_CREATE='''CREATE TABLE janus_client_intents(
 id TEXT PRIMARY KEY NOT NULL,
 owner TEXT NOT NULL,
 review_id TEXT NOT NULL,
 action TEXT NOT NULL CHECK(action IN ('adopt','undo')),
 request_key TEXT NOT NULL,
 phase TEXT NOT NULL CHECK(phase IN ('staged','uncertain','confirmed')),
 target_json TEXT NOT NULL,
 choice_index INTEGER,
 parent_key TEXT,
 parent_receipt TEXT,
 receipt_json TEXT,
 UNIQUE(owner,review_id,action),
 UNIQUE(owner,request_key),
 CHECK((action='adopt' AND choice_index IS NOT NULL AND parent_key IS NULL AND parent_receipt IS NULL) OR
       (action='undo' AND choice_index IS NULL AND parent_key IS NOT NULL AND parent_receipt IS NOT NULL)),
 CHECK((phase='confirmed' AND receipt_json IS NOT NULL) OR (phase!='confirmed' AND receipt_json IS NULL))
)'''
_FIELDS='id,owner,review_id,action,request_key,phase,target_json,choice_index,parent_key,parent_receipt,receipt_json'
_REVIEW=re.compile(r'[0-9a-f]{64}\Z')

def _text(x):return _raw(x).decode('ascii')
def _key(key):
    key=uuid.uuid4().hex if key is None else key
    require(type(key)is str and 1<=len(key)<=128 and key.isascii(),'invalid request key')
    return key

def _target(target):
    if isinstance(target,(str,os.PathLike)):
        with pathlib.Path(target).open('rb') as f:data=f.read(1024*1024+1)
        require(len(data)<=1024*1024,'target descriptor too large')
        target=json.loads(data,object_pairs_hook=unique)
    require(type(target)is dict and set(target)=={'schema','owner','project'} and target['schema']=='janus.target/1'
        and type(target['owner'])is str and target['owner'] and '\0' not in target['owner']
        and type(target['project'])is str and os.path.isabs(target['project']) and '\0' not in target['project'],
        'expected pinned registered-project target')
    return json.loads(_text(target))

class DecisionJournal:
    """Caller owns a dedicated, idle file-backed SQLite journal connection.
    The record methods capture explicit application decisions, not authorization.
    """
    def __init__(self,db,*,create=False):
        self.db=db
        require(type(create)is bool,'explicit create flag required');self._ready()
        if create:
            with self._write(creating=True):db.execute(_CREATE)
        self._schema()
    def _schema(self):
        db=self.db
        row=db.execute('SELECT sql FROM main.sqlite_schema WHERE type="table" AND name=?',(_TABLE,)).fetchone()
        require(row and row[0]==_CREATE,'missing or incompatible decision intent journal')
        for schema in ('main','temp'):
            require(not db.execute('SELECT 1 FROM '+schema+'.sqlite_schema WHERE type="trigger" AND tbl_name=?',(_TABLE,)).fetchone(),
                    'decision intent journal must have no triggers')
    def _ready(self):
        db=self.db
        require(isinstance(db,sqlite3.Connection) and not db.in_transaction and db.isolation_level is not None
                and getattr(db,'autocommit',-1)==getattr(sqlite3,'LEGACY_TRANSACTION_CONTROL',-1) and db.row_factory is None,
                'journal requires idle SQLite connection with default transaction/row control')
        require(any(row[1]=='main' and row[2] for row in db.execute('PRAGMA database_list')),'journal requires file-backed SQLite')
        require(db.execute('PRAGMA main.synchronous').fetchone()[0]>=2 and db.execute('PRAGMA main.journal_mode').fetchone()[0].lower() not in ('off','memory'),
                'journal requires synchronous FULL/EXTRA and durable journal mode')
    @contextlib.contextmanager
    def _write(self,*,creating=False):
        self._ready()
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if not creating:self._schema()
            yield
            if creating:self._schema()
    @staticmethod
    def _decode(row):
        require(row,'unknown intent')
        ident,owner,review,action,key,phase,target,index,parent,parent_receipt,receipt=row
        return dict(id=ident,owner=owner,review_id=review,action=action,key=key,phase=phase,target=json.loads(target),
                    index=index,parent_key=parent,parent_receipt=parent_receipt,receipt=None if receipt is None else json.loads(receipt))
    def _get(self,ident):
        return self._decode(self.db.execute('SELECT '+_FIELDS+' FROM main.janus_client_intents WHERE id=?',(ident,)).fetchone())
    def get(self,ident):self._ready();return self._get(ident)
    def list(self):
        self._ready();return [self._decode(r) for r in self.db.execute('SELECT '+_FIELDS+' FROM main.janus_client_intents ORDER BY rowid')]
    def _record(self,target,review,action,key,index,parent,parent_receipt):
        require(type(review)is str and _REVIEW.fullmatch(review),'invalid review identity')
        key=_key(key);ident=uuid.uuid4().hex
        with self._write():
            self.db.execute('INSERT INTO main.janus_client_intents ('+_FIELDS+') VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (ident,target['owner'],review,action,key,'staged',_text(target),index,parent,parent_receipt,None))
        return self.get(ident)
    def record_adoption(self,target,review_id,index,*,key=None):
        """Record a caller's deliberately selected index; never contact provider."""
        require(type(index)is int and 0<=index<256,'invalid selected index')
        return self._record(_target(target),review_id,'adopt',key,index,None,None)
    def record_undo(self,adoption_intent_id,*,key=None):
        """Record a separate explicit reversal of this journal's confirmed adoption."""
        a=self.get(adoption_intent_id)
        require(a['phase']=='confirmed' and a['action']=='adopt','undo needs confirmed adoption intent')
        return self._record(a['target'],a['review_id'],'undo',key,None,a['key'],a['receipt']['id'])
    def _claim(self,ident):
        with self._write():
            a=self._get(ident)
            require(a['phase']=='staged','intent already claimed; reconcile, never redispatch')
            require(self.db.execute('UPDATE main.janus_client_intents SET phase="uncertain" WHERE id=? AND phase="staged"',(ident,)).rowcount==1,'intent already claimed')
        now=self.get(ident);require(now==dict(a,phase='uncertain'),'intent changed after claim; no dispatch')
        return now
    @staticmethod
    def _receipt(a,c):
        require(c.owner==a['owner'],'different application owner')
        receipt=c.recover(a['review_id'],a['action'],a['key'])
        h=c.inspect(a['review_id'])
        require(h['owner']==a['owner'] and h['id']==a['review_id'] and h.get('requests',{}).get(a['action'])==a['key']
                and _text(h.get(a['action']))==_text(receipt),'unconfirmed receipt identity')
        require(type(receipt)is dict and {'id','key','base','state','input','quote','parent'}<=receipt.keys()
                and type(receipt.get('id'))is str and receipt['id'] and _num(receipt.get('base'))
                and receipt.get('key')==('ha' if a['action']=='adopt' else 'hu')+a['review_id'][:30] and type(receipt.get('state'))is dict,
                'invalid confirmed receipt shape')
        if a['action']=='adopt':
            require(h['status']in ('adopted','reversed') and h['index']==a['index'] and receipt.get('parent') is None
                and type(receipt.get('input'))is dict and type(receipt.get('quote'))is dict,'different selected adoption')
        else:
            require(h['status']=='reversed' and h.get('requests',{}).get('adopt')==a['parent_key']
                and h.get('adopt',{}).get('id')==a['parent_receipt'] and receipt.get('parent')==a['parent_receipt']
                and receipt.get('input') is None and receipt.get('quote') is None,'different reversal parent')
        return receipt
    def _confirm(self,a,receipt):
        with self._write():
            now=self._get(a['id']);require(all(now[k]==a[k] for k in ('owner','review_id','action','key','target','index','parent_key','parent_receipt')),'intent changed')
            if now['phase']=='confirmed':require(_text(now['receipt'])==_text(receipt),'conflicting confirmed receipt')
            else:
                require(now['phase']=='uncertain','intent not claimed')
                require(self.db.execute('UPDATE main.janus_client_intents SET phase="confirmed",receipt_json=? WHERE id=? AND phase="uncertain"',(_text(receipt),a['id'])).rowcount==1,'intent changed')
        return self.get(a['id'])
    def dispatch(self,ident,*,node=None):
        """Explicit one-time worker claim and dispatch. Errors leave uncertainty;
        reconcile separately, never call dispatch again on this intent.
        """
        a=self._claim(ident)
        with client(a['target'],node=node) as c:
            require(c.owner==a['owner'],'different application owner')
            if a['action']=='adopt':c.approve_keyed(a['review_id'],a['index'],a['key'])
            else:c.undo_keyed(a['review_id'],a['key'],a['parent_key'])
            receipt=self._receipt(a,c)
        return self._confirm(a,receipt)
    def reconcile(self,ident,*,node=None):
        """Read original owner's receipt only, never dispatch. A confirmed
        local record is returned without probing provider availability.
        """
        a=self.get(ident)
        if a['phase']=='confirmed':return a
        require(a['phase']=='uncertain','intent not dispatched')
        with client(a['target'],node=node) as c:receipt=self._receipt(a,c)
        return self._confirm(a,receipt)

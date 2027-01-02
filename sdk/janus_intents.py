"""Opt-in application-owned durable intent journal for registered Janus owners.
No scheduler, automatic approval, retry, target fallback or distributed transaction.
"""
from __future__ import annotations
import contextlib,json,os,pathlib,re,sqlite3,uuid
if __package__:
    from .janus import client
    from .janus_codec import _raw,_num,_check as require
    from .janus_stream import unique
    from .compose_document_client import digest, quote_bundle
else:
    from janus import client
    from janus_codec import _raw,_num,_check as require
    from janus_stream import unique
    from compose_document_client import digest, quote_bundle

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

_COMPOSE='janus.compose-intent/1'
_REGISTERED='janus.target/1'

def _resource(resource):
    require(type(resource)is str and 1<=len(resource)<=256 and all(32<=ord(c)<=126 for c in resource) and resource.strip()==resource,
            'expected stable application resource ID')
    return resource

def _compose_inputs(bundle,pin):
    return [dict(pin=pin,index=i,**({'bundle':bundle} if i==0 else {})) for i in range(len(bundle['variants']))]

def _compose_evidence(h,owner,review,pin,index=None):
    require(type(h)is dict and h.get('owner')==owner and h.get('id')==review and h.get('pin')==pin
            and type(pin)is str and bool(_REVIEW.fullmatch(pin)) and digest(h['bundle'])==pin,
            'different Compose review evidence')
    b=h['bundle'];spec=b['spec'];quotes=quote_bundle(b)
    require(spec.get('schema')=='compose.json/1' and spec.get('order') in ('min','max') and h['metric']==spec['metric'] and h['order']==spec['order'] and digest(h['quotes'])==digest(quotes)
            and digest(h['before'])==digest(spec['base']) and _num(h['revision']) and h['revision']==spec['base']['revision'],
            'different Compose review display')
    require(digest(h['inputs'])==digest(_compose_inputs(b,pin)),'different Compose input alternatives')
    if h.get('status')=='prepared':
        require('index' in h and 'receipt' in h and h['index'] is None and h['receipt'] is None and h.get('adopt') is None and h.get('undo') is None and not h.get('requests'),'invalid prepared Compose evidence')
    allowed=[i for i,q in enumerate(quotes)if q['eligible']]
    winner=(min if spec['order']=='min'else max)(allowed,key=lambda i:quotes[i][spec['metric']],default=None)
    require((h['winner'] is None if winner is None else type(h['winner'])is int and h['winner']==winner) and (index is None or type(index)is int and index in allowed),
            'different Compose winner or ineligible choice')
    return b

def _compose_target(resource,h,index):
    require(type(h)is dict and h.get('status')=='prepared' and type(h.get('owner'))is str and h['owner'] and '\0' not in h['owner']
            and type(h.get('id'))is str and _REVIEW.fullmatch(h['id']),
            'expected original prepared Compose inspection')
    _compose_evidence(h,h['owner'],h['id'],h.get('pin'),index)
    return dict(schema=_COMPOSE,owner=h['owner'],resource=_resource(resource),pin=h['pin'])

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
    def record_compose_adoption(self,resource,review,index,*,key=None):
        """Stage a displayed, inspected Compose decision; no provider call."""
        require(type(index)is int and 0<=index<256,'invalid selected index')
        return self._record(_compose_target(resource,review,index),review['id'],'adopt',key,index,None,None)
    def record_undo(self,adoption_intent_id,*,key=None):
        """Record a separate explicit reversal of this journal's confirmed adoption."""
        a=self.get(adoption_intent_id)
        require(a['phase']=='confirmed' and a['action']=='adopt','undo needs confirmed adoption intent')
        return self._record(a['target'],a['review_id'],'undo',key,None,a['key'],a['receipt']['id'])
    def _claim(self,ident,schema=_REGISTERED):
        with self._write():
            a=self._get(ident)
            require(a['target'].get('schema')==schema,'wrong intent dispatch API')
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
        require(a['target'].get('schema')==_REGISTERED,'wrong intent reconciliation API')
        if a['phase']=='confirmed':return a
        require(a['phase']=='uncertain','intent not dispatched')
        with client(a['target'],node=node) as c:receipt=self._receipt(a,c)
        return self._confirm(a,receipt)


    @staticmethod
    def _compose_context(a,resource,c):
        require(a['target'].get('schema')==_COMPOSE and a['target']['resource']==_resource(resource)
                and a['target']['owner']==a['owner'] and c.owner==a['owner'],
                'different original Compose resource or owner')
    def _compose_parent(self,a):
        self._ready()
        p=self._decode(self.db.execute('SELECT '+_FIELDS+' FROM main.janus_client_intents WHERE owner=? AND request_key=?',(a['owner'],a['parent_key'])).fetchone())
        require(p['action']=='adopt' and p['phase']=='confirmed' and p['target']==a['target'] and p['review_id']==a['review_id']
                and p['receipt']['id']==a['parent_receipt'],'different original confirmed Compose adoption')
        return p
    async def _compose_receipt(self,a,c):
        h=await c.inspect(a['review_id'])
        b=_compose_evidence(h,a['owner'],a['review_id'],a['target']['pin'],a['index'])
        r=await c.recover(a['review_id'],a['action'],a['key'])
        require(type(r)is dict and {'id','key','base','state','input','quote','parent'}<=r.keys() and _num(r['base']) and h.get('requests',{}).get(a['action'])==a['key'] and _text(h.get(a['action']))==_text(r)
                and type(r.get('id'))is str and re.fullmatch('[0-9a-f]{32}',r['id'])
                and r.get('key')==('ha' if a['action']=='adopt' else 'hu')+a['review_id'][:30],
                'unconfirmed Compose receipt')
        base=b['spec']['base'];rev=base['revision']
        if a['action']=='adopt':
            i=a['index']
            expected={**base,b['spec']['write']:b['variants'][i]['draft'],'revision':rev+1}
            require(h['status'] in ('adopted','reversed') and _num(h['index']) and h['index']==i and r['base']==rev and r.get('parent') is None
                    and digest(r['state'])==digest(expected) and digest(r['input'])==digest(_compose_inputs(b,a['target']['pin'])[i])
                    and digest(r['quote'])==digest(h['quotes'][i]),'different selected Compose adoption')
        else:
            parent=self._compose_parent(a)
            require(h['status']=='reversed' and _num(h['index']) and h['index']==parent['index'] and _text(h['adopt'])==_text(parent['receipt']) and h.get('requests',{}).get('adopt')==a['parent_key']
                    and h['adopt']['id']==a['parent_receipt'] and r['parent']==a['parent_receipt']
                    and r['base']==rev+1 and r['input'] is None and r['quote'] is None
                    and digest(r['state'])==digest({**base,'revision':rev+2}),'different Compose reversal parent or state')
        return r
    async def dispatch_compose(self,ident,resource,session):
        """Borrow an existing caller-bound Compose session; claim just once."""
        before=self.get(ident);self._compose_context(before,resource,session)
        a=self._claim(ident,_COMPOSE);self._compose_context(a,resource,session)
        h=await session.inspect(a['review_id'])
        _compose_evidence(h,a['owner'],a['review_id'],a['target']['pin'],a['index'])
        if a['action']=='adopt':
            require(h['status']=='prepared','Compose review is no longer prepared')
            ack=await session.approve(a['review_id'],a['index'],a['key'])
        else:
            parent=self._compose_parent(a)
            require(h['status']=='adopted' and _num(h['index']) and h['index']==parent['index'] and _text(h['adopt'])==_text(parent['receipt']) and h.get('requests',{}).get('adopt')==a['parent_key']
                    and h['adopt']['id']==a['parent_receipt'],'different original Compose adoption')
            original=await session.recover(a['review_id'],'adopt',a['parent_key'])
            require(_text(original)==_text(h['adopt']),'different original Compose adoption')
            ack=await session.undo(a['review_id'],a['key'],a['parent_key'])
        receipt=await self._compose_receipt(a,session)
        require(_text(ack)==_text(receipt),'unconfirmed Compose acknowledgement')
        return self._confirm(a,receipt)
    async def reconcile_compose(self,ident,resource,session):
        """Resolve original key only; never redispatch, never close borrowed session."""
        a=self.get(ident);self._compose_context(a,resource,session)
        if a['phase']=='confirmed':return a
        require(a['phase']=='uncertain','intent not dispatched')
        return self._confirm(a,await self._compose_receipt(a,session))

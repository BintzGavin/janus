"""Application-owned JSON document provider, interoperable with Node's row format."""
import copy,fcntl,inspect,json,os,re,stat,tempfile,uuid
from pathlib import Path
if __package__:
    from .janus_codec import _check as check,_num as num,_raw as raw,_hash as digest
else:
    from janus_codec import _check as check,_num as num,_raw as raw,_hash as digest
if __package__:
    from .janus_owner import card,result,status,changes
else:
    from janus_owner import card,result,status,changes
if __package__:
    from .janus_service import Methods
else:
    from janus_service import Methods

def object_(v):return type(v)is dict
def token():return uuid.uuid4().hex
def sync(value):
    if inspect.isawaitable(value):
        if inspect.iscoroutine(value):value.close()
        raise ValueError('callbacks must be synchronous')
    return value

class JSONFileStore:
    """A dedicated local JSON file shared by cooperating POSIX writers."""
    def __init__(self,path):
        self.path=Path(path).absolute()
        self.lock=Path(str(self.path)+'.janus.lock')
        self._regular()
    def _regular(self):
        st=self.path.lstat()
        check(stat.S_ISREG(st.st_mode)and st.st_nlink==1,'use a dedicated regular JSON file')
    def text(self):
        self._regular()
        return self.path.read_bytes().decode('utf-8')
    def read(self):
        text=self.text();doc=json.loads(text)
        check(object_(doc),'expected object at document root')
        has_meta='_janus'in doc;meta=doc.pop('_janus',None);raw(doc)
        return dict(state=doc,text=text,**(dict(meta=meta)if has_meta else {}))
    def commit(self,base,next):
        check(type(base.get('text'))is str and object_(next.get('state'))and '_janus'not in next['state'],'invalid document replacement')
        raw(next['state'])
        body=(json.dumps({**next['state'],'_janus':next['meta']},ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode()
        fd=os.open(self.lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        tmp=None
        try:
            st=os.fstat(fd)
            check(stat.S_ISREG(st.st_mode)and st.st_nlink==1,'use a dedicated regular lock file')
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('file owner busy') from None
            if self.text()!=base['text']:return False
            with tempfile.NamedTemporaryFile(mode='wb',dir=self.path.parent,prefix=self.path.name+'.',delete=False)as f:
                tmp=f.name
                f.write(body);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path);tmp=None
            directory=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(directory)
            finally:os.close(directory)
            return True
        finally:
            if tmp is not None:os.unlink(tmp)
            os.close(fd)

class SQLiteDocumentStore:
    """An idle application-owned sqlite3 connection; one existing TEXT row."""
    def __init__(self,db,table,id):
        check(type(table)is str and re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*',table)and not table.lower().startswith('sqlite_'),'invalid document table')
        check(type(id)is str and 1<=len(id)<=128 and '\0'not in id,'invalid document ID')
        id.encode('utf-8')
        self.db,self.id=db,id
        self.select=f'SELECT body FROM "{table}" WHERE id COLLATE BINARY = ? LIMIT 2'
        self.update=f'UPDATE OR ABORT "{table}" SET body = ? WHERE id COLLATE BINARY = ? AND body COLLATE BINARY = ?'
    def idle(self):check(not self.db.in_transaction,'use an idle application SQLite connection')
    def text(self):
        rows=self.db.execute(self.select,(self.id,)).fetchall()
        check(len(rows)==1 and type(rows[0][0])is str,'expected exactly one existing JSON text document')
        return rows[0][0]
    def read(self):
        self.idle();text=self.text();doc=json.loads(text)
        check(object_(doc),'expected JSON document object')
        has_meta='_janus'in doc;meta=doc.pop('_janus',None);raw(doc)
        return dict(state=doc,text=text,**(dict(meta=meta)if has_meta else {}))
    def commit(self,base,next):
        self.idle();check(type(base.get('text'))is str and object_(next.get('state'))and '_janus'not in next['state'],'invalid document replacement')
        raw(next['state'])
        body=json.dumps({**next['state'],'_janus':next['meta']},ensure_ascii=False,allow_nan=False,separators=(',',':'))
        self.db.execute('BEGIN IMMEDIATE')
        try:
            if self.text()!=base['text']:
                self.db.execute('ROLLBACK');return False
            before=self.db.total_changes
            check(self.db.execute(self.update,(body,self.id,base['text'])).rowcount==1,'document update did not affect exactly one row')
            check(self.text()==body,'document write changed unexpectedly')
            # SQLite counts ordinary trigger and foreign-key writes in total_changes.
            check(self.db.total_changes-before==1,'document update changed other SQLite rows')
            self.db.execute('COMMIT');return True
        except BaseException:
            if self.db.in_transaction:self.db.execute('ROLLBACK')
            raise

def _own_staged_review(rows,row):
    """Detach the only review the request can mutate.

    A normal persisted JSON journal has no cross-review object aliases.
    If a custom in-process snapshot does share the mutable row/native key
    objects (or contains unfamiliar containers), copy the old forest instead.
    """
    at=next(i for i,x in enumerate(rows)if x is row)
    targets={id(row)}
    if type(row)is dict and type(row.get('native'))is dict:targets.add(id(row['native']))
    pending=[x for i,x in enumerate(rows)if i!=at];seen=set()
    while pending:
        v=pending.pop()
        if id(v) in targets:
            rows[:]=copy.deepcopy(rows);return rows[at]
        t=type(v)
        if t in (dict,list):
            if id(v) in seen:continue
            seen.add(id(v))
            if t is dict:
                if any(type(k)is not str for k in v):
                    rows[:]=copy.deepcopy(rows);return rows[at]
                pending.extend(v.values())
            else:pending.extend(v)
        elif v is not None and t not in (str,int,float,bool):
            rows[:]=copy.deepcopy(rows);return rows[at]
    rows[at]=copy.deepcopy(row)
    return rows[at]

class DocumentProvider(Methods):
    """One document and its receipt journal, with trusted synchronous callbacks."""
    def __init__(self,storage,app,*,contract,create=False,clock='revision',gate='ok',_staged_journal=False):
        check(type(create)is bool and all(type(x)is str and x for x in (contract,clock,gate)),'expected document contract')
        check(all(callable(getattr(app,n,None))for n in ('view','quote','apply','undo')),'expected view, quote, apply and undo')
        self.storage,self.app,self.clock,self.gate=storage,app,clock,gate
        self._staged_journal=_staged_journal
        self.spec=dict(store='json',clock=clock,gate=gate,contract=contract)
        self.closed=self.busy=False
        first=self.load();self.view(first['state'])
        self.owner=str(uuid.uuid4()) if create else (first.get('meta')or{}).get('owner')
        if create:
            check('meta'not in first,'document already enabled')
            self.save(first,dict(state=first['state'],meta=dict(schema='janus.document/1',owner=self.owner,spec=self.spec,serial=0,reviews=[])))
        else:self.verify(first)
    def load(self):
        pair=self.storage.read()
        check(object_(pair)and object_(pair.get('state')),'invalid application document')
        return pair
    def verify(self,pair):
        m=pair.get('meta')
        check(object_(m)and m.get('schema')=='janus.document/1'and type(self.owner)is str and self.owner and m.get('owner')==self.owner and raw(m.get('spec'))==raw(self.spec)and num(m.get('serial'))and type(m.get('reviews'))is list,'wrong document owner or application contract')
    def save(self,prior,pair):
        check(self.storage.commit(prior,pair)is True,'document changed; reopen and inspect before another decision')
    def view(self,state):
        v=copy.deepcopy(sync(self.app.view(copy.deepcopy(state))))
        check(object_(v)and num(v.get(self.clock)),'invalid application revision');raw(v);return v
    def quote(self,state,x):
        q=copy.deepcopy(sync(self.app.quote(copy.deepcopy(state),copy.deepcopy(x))))
        check(object_(q)and type(q.get(self.gate))is bool,'missing eligibility');raw(q);return q
    def close(self):self.closed=True
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
    def _transaction(self,write,fn,*,borrow_reviews=False):
        check(not self.closed and not self.busy,'document closed or busy');self.busy=True
        try:
            prior=self.load();self.verify(prior)
            state=copy.deepcopy(prior['state'])
            # Only the private detached stage may borrow untouched review values.
            reviews=list(prior['meta']['reviews']) if self._staged_journal and borrow_reviews else copy.deepcopy(prior['meta']['reviews'])
            value=copy.deepcopy(fn(state,reviews))
            if write and (raw(state)!=raw(prior['state'])or reviews!=prior['meta']['reviews']):
                serial=prior['meta']['serial']+1;check(num(serial),'cannot write document')
                self.save(prior,dict(state=state,meta={**prior['meta'],'serial':serial,'reviews':reviews}))
            return value
        finally:self.busy=False
    def update(self,edit):
        def change(state,_):
            before=self.view(state)[self.clock]
            sync(edit(state))
            v=self.view(state);check(v[self.clock]==before+1,'expected exactly one revision');return v
        return self._transaction(True,change,borrow_reviews=True)
    def _request(self,op,*args,_receipt=False,_history_check=None):
        check(not _receipt or op in ('approveKeyed','undoKeyed'),'receipt requires a keyed decision')
        check(_history_check is None or op=='history','review check requires history')
        arities={'state':(0,),'history':(0,),'inspect':(1,),'review':(2,3),'resume':(0,),'approve':(2,),'approveKeyed':(3,),'undo':(1,),'undoKeyed':(3,)}
        check(len(args)in arities.get(op,()),'invalid operation or arity')
        def handle(state,rows):
            def create(xs,metric,order,prior,parent=None):
                check(type(xs)is list and 0<len(xs)<=256 and len(raw(xs))<=240000,'invalid alternatives')
                check(type(metric)is str and metric and order in ('min','max'),'choose metric and min or max')
                xs=copy.deepcopy(xs);check(all(object_(x)for x in xs),'choice must be an object')
                before=self.view(state);quotes=[self.quote(state,x)for x in xs]
                eligible=[i for i,q in enumerate(quotes)if q[self.gate]]
                check(all(type(quotes[i].get(metric))is int for i in eligible),'expected integer metric')
                winner=(min if order=='min'else max)(eligible,key=lambda i:quotes[i][metric],default=None)
                plan=dict(v=1,kind='decision',owner=self.owner,nonce=token(),generation=None,base=before[self.clock],inputs=xs,quotes=quotes)
                r=dict(id=digest(plan),prior=prior,metric=metric,order=order,winner=winner,plan=plan,before=before)
                if parent:r['delta']=changes(parent,r)
                rows.append(r);return result(r,parent is not None)
            if op=='state':return self.view(state)
            if op=='history':
                history=[]
                for j,r in enumerate(rows):
                    if _history_check:
                        check(r['plan']['owner']==self.owner and digest(r['plan'])==r['id'],'unknown or damaged decision')
                        _history_check(dict(**result(r),owner=self.owner,**(dict(requests=r['native'])if 'native'in r else {}),inputs=r['plan']['inputs'],before=r['before'],adopt=r.get('adopt'),undo=r.get('undo')))
                    superseded=status(r)=='prepared'and j<len(rows)-1
                    history.append(dict(**card(r),superseded=superseded,displayStatus='superseded'if superseded else status(r),winner=r['winner'],metric=r['metric'],order=r['order'],value=None if r['winner']is None else r['plan']['quotes'][r['winner']][r['metric']]))
                return history
            latest=rows[-1]if rows else None
            if op=='review':return create(args[0],args[1],args[2]if len(args)==3 else 'max',latest['id']if latest else None)
            r=next((x for x in rows if x['id']==args[0]),None)if args else latest
            check(r and r['plan']['owner']==self.owner and digest(r['plan'])==r['id'],'unknown or damaged decision')
            if op=='inspect':
                return dict(**result(r),owner=self.owner,**(dict(requests=r['native'])if 'native'in r else {}),inputs=r['plan']['inputs'],before=r['before'],adopt=r.get('adopt'),undo=r.get('undo'))
            if self._staged_journal and op in ('approve','approveKeyed','undo','undoKeyed'):
                r=_own_staged_review(rows,r)
                latest=rows[-1]
            undo=op in ('undo','undoKeyed')
            keyed=op in ('approveKeyed','undoKeyed')
            action='undo'if undo else'adopt'
            if keyed:
                key=args[1]if undo else args[2]
                valid=lambda v:type(v)is str and 0<len(v)<=128 and v.isascii()
                check(valid(key),'invalid request key')
                keys=r.setdefault('native',{})
                if r.get(action):check(keys.get(action)==key,'already decided by another request')
                if undo:check(valid(args[2])and keys.get('adopt')==args[2]and key!=args[2],'wrong approval')
                keys[action]=key
                if status(r)=='prepared':check(latest['id']==r['id']and raw(self.view(state))==raw(r['before']),'review changed, recompare')
            if not undo and status(r)=='prepared':
                if latest['id']!=r['id']:return result(latest,True)
                if raw(self.view(state))!=raw(r['before']):return create(r['plan']['inputs'],r['metric'],r['order'],r['id'],r)
            if op=='resume':return result(r)
            p=r['plan']
            if undo:
                check('adopt'in r,'nothing committed')
                if r.get('undo'):return r['undo'] if _receipt else result(r)
                check(raw(self.view(state))==raw(r['adopt']['state']),'later changes prevent undo')
                choice=quote=None;sync(self.app.undo(state))
            else:
                i=args[1];check(num(i)and i<len(p['quotes'])and p['quotes'][i][self.gate]is True,'ineligible selection')
                if r.get('adopt'):
                    check(r['index']==i,'different selection');return r['adopt'] if _receipt else result(r)
                choice,quote=p['inputs'][i],p['quotes'][i]
                check(raw(self.quote(state,choice))==raw(quote),'projection changed')
                sync(self.app.apply(state,copy.deepcopy(choice)));r['index']=i
            base=p['base']+int(undo);v=self.view(state)
            check(v[self.clock]==base+1,'expected exactly one revision')
            if undo:check(raw(v)==raw({**r['before'],self.clock:base+1}),'undo did not restore application view')
            receipt=dict(id=token(),key=('hu'if undo else'ha')+r['id'][:30],base=base,state=v,input=choice,quote=quote,parent=r['adopt']['id']if undo else None)
            raw(receipt);r[action]=receipt;return receipt if _receipt else result(r)
        return self._transaction(op in ('review','resume','approve','approveKeyed','undo','undoKeyed'),handle,
                                 borrow_reviews=op!='history' or _history_check is None)

def document_provider(storage,app,**options):
    return DocumentProvider(storage,app,**options)
def bind_sqlite_document(db,app,*,table,id,**options):
    return document_provider(SQLiteDocumentStore(db,table,id),app,**options)

def bind_json(path,app,**options):
    return document_provider(JSONFileStore(path),app,**options)

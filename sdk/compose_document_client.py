"""Native Python decision client for an existing Node Compose JSON document.

This does not execute, translate or replay JavaScript policies. It applies only
a previously saved eligible projection, using the ordinary document journal.
"""
import copy,hashlib,json,re,threading
from contextlib import contextmanager
if __package__:
    from .janus_codec import _check as check,_num as num,MAX
    from .janus_document import DocumentProvider
else:
    from janus_codec import _check as check,_num as num,MAX
    from janus_document import DocumentProvider

def canonical(value,depth=0):
    """Exact Compose JS canonical encoding for the supported JSON subset."""
    check(depth<=48,'document nested too deeply')
    if value is None or type(value)is bool or type(value)is int and abs(value)<=MAX:
        return json.dumps(value,separators=(',',':'))
    if type(value)is str:
        value.encode('utf-8')
        return json.dumps(value,ensure_ascii=False,separators=(',',':'))
    if type(value)is list:
        return '['+','.join(canonical(v,depth+1)for v in value)+']'
    check(type(value)is dict and all(type(k)is str and bool(k) and all(32<=ord(c)<=126 for c in k)for k in value),
          'use simple JSON values and printable ASCII keys')
    return '{'+','.join(canonical(k)+':'+canonical(value[k],depth+1)for k in sorted(value))+'}'

def digest(value):return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()

def quote_bundle(bundle):
    out=[]
    for v in bundle['variants']:
        metrics=v['metrics']
        check(type(metrics)is dict and all(type(x)is int and abs(x)<=MAX for x in metrics.values())and
              not any(k in metrics for k in ('strategy','eligible','excess','changed','effect')),'invalid archived metrics')
        check(type(v['label'])is str and type(v['eligible'])is bool and type(v['changed'])is bool,'invalid archived choice')
        out.append(dict(**metrics,strategy=v['label'],eligible=v['eligible'],excess=v['excess'],changed=v['changed'],effect=digest(v['draft'])))
    return out

class _Storage:
    """Quarantine writes after an adapter reports an uncertain commit."""
    def __init__(self,storage):
        check(callable(getattr(storage,'read',None))and callable(getattr(storage,'commit',None)),'expected document storage')
        self.storage=storage;self.uncertain=False
    def read(self):return self.storage.read()
    def allow_write(self):
        check(not self.uncertain,'document commit outcome uncertain; reopen and inspect the original owner before another decision')
    def commit(self,prior,next):
        self.allow_write()
        try:result=self.storage.commit(prior,next)
        except BaseException as cause:
            self.uncertain=True
            raise ValueError('document commit outcome uncertain; reopen and inspect the original owner before another decision') from cause
        if type(result)is not bool:
            self.uncertain=True
            raise ValueError('document commit outcome uncertain; storage returned a non-boolean result')
        return result

def _same(a,b):return digest(a)==digest(b)

def _request_key(value):return type(value)is str and 0<len(value)<=128 and value.isascii()

def _check_receipts(r,bundle,inputs,quotes):
    """Check journal self-consistency; this is not storage authentication."""
    spec=bundle['spec'];base=spec['base'];revision=base['revision'];review=r['id']
    check(num(r['revision'])and r['revision']==revision,'invalid evidence revision')
    adopt,undo=r.get('adopt'),r.get('undo');requests=r.get('requests',{})
    check(type(requests)is dict,'invalid receipt request keys')
    if adopt is None:
        check(undo is None and r['index']is None and not requests and r['receipt']is None,
              'invalid prepared receipt')
        return
    index=r['index']
    check(type(adopt)is dict and num(index)and index<len(quotes)and quotes[index]['eligible']is True and
          set(requests)==({'adopt','undo'}if undo is not None else {'adopt'})and
          _request_key(requests.get('adopt')),'invalid approval receipt')
    def identity(receipt,prefix):
        return {'id','key','base','state','input','quote','parent'}<=set(receipt)and type(receipt.get('id'))is str and bool(re.fullmatch('[0-9a-f]{32}',receipt['id']))and receipt.get('key')==prefix+review[:30]
    selected={**base,spec['write']:bundle['variants'][index]['draft'],'revision':revision+1}
    check(identity(adopt,'ha')and num(adopt.get('base'))and adopt['base']==revision and
          adopt.get('parent')is None and _same(adopt.get('state'),selected)and
          _same(adopt.get('input'),inputs[index])and _same(adopt.get('quote'),quotes[index]),
          'invalid approval receipt')
    if undo is None:
        check(r['receipt']==adopt['id'],'invalid approval receipt')
        return
    check(type(undo)is dict and _request_key(requests.get('undo'))and requests['undo']!=requests['adopt']and
          identity(undo,'hu')and undo['id']!=adopt['id']and num(undo.get('base'))and undo['base']==revision+1 and
          undo.get('parent')==adopt['id']and undo.get('input')is None and undo.get('quote')is None and
          _same(undo.get('state'),{**base,'revision':revision+2})and r['receipt']==undo['id'],
          'invalid reversal receipt')

class _Application:
    def __init__(self):self.active=None
    def view(self,state):
        check(type(state)is dict and '_janus'not in state,'expected document state without reserved metadata')
        return state
    def prepare(self,r):
        inputs=r['inputs']
        check(type(inputs)is list and len(inputs)>0 and type(inputs[0])is dict and 'bundle'in inputs[0],'missing Compose evidence')
        bundle=inputs[0]['bundle'];pin=digest(bundle)
        spec=bundle['spec'];base=spec['base'];write=spec['write'];variants=bundle['variants']
        check(spec.get('schema')=='compose.json/1' and type(write)is str and re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*',write)and write!='revision'and
              type(base)is dict and write in base and num(base.get('revision'))and
              type(variants)is list and len(variants)==len(inputs) and
              r['metric']==spec['metric']and r['order']==spec['order']and digest(r['before'])==digest(base),
              'invalid Compose evidence contract')
        check(all(type(x)is dict and x.get('pin')==pin and type(x.get('index'))is int and x['index']==i for i,x in enumerate(inputs)),'invalid evidence')
        quotes=quote_bundle(bundle)
        check(digest(r['quotes'])==digest(quotes),'invalid evidence quotes')
        metric,order=spec['metric'],spec['order']
        check(type(metric)is str and bool(metric) and order in ('min','max'),'invalid evidence ranking')
        eligible=[i for i,q in enumerate(quotes)if q['eligible']]
        check(all(type(quotes[i].get(metric))is int for i in eligible),'invalid evidence ranking metric')
        winner=(min if order=='min'else max)(eligible,key=lambda i:quotes[i][metric],default=None)
        check((winner is None and r['winner']is None)or(type(r['winner'])is int and r['winner']==winner),'invalid evidence winner')
        _check_receipts(r,bundle,inputs,quotes)
        self.active=dict(bundle=bundle,index=r['index'],pin=pin,quotes=quotes,base=digest(base))
        return bundle,pin
    def quote(self,state,choice):
        a=self.active
        check(a and a['pin']==choice.get('pin')and a['base']==digest(state),'state changed, recompare')
        i=choice.get('index');check(num(i)and i<len(a['quotes']),'invalid branch index')
        return a['quotes'][i]
    def _apply(self,state,index,undo=False):
        a=self.active;b=a['bundle'];spec=b['spec'];base=spec['base'];write=spec['write']
        check(num(index)and index<len(b['variants'])and b['variants'][index]['eligible']is True,'ineligible selection')
        selected={**base,write:b['variants'][index]['draft'],'revision':base['revision']+1}
        check(digest(state)==digest(selected if undo else base),'state changed, recompare')
        state[write]=copy.deepcopy((base if undo else selected)[write]);state['revision']+=1
    def apply(self,state,choice):
        check(self.active and self.active['pin']==choice.get('pin'),'review mismatch')
        self._apply(state,choice['index'])
    def undo(self,state):self._apply(state,self.active['index'],True)

class ComposeDocumentClient:
    """Borrow one existing document storage owner; execute no policy code."""
    def __init__(self,storage,*,owner):
        check(type(owner)is str and owner,'supply the original owner')
        self._lock=threading.Lock();self._closed=False
        self._storage=_Storage(storage);self._app=_Application()
        self._api=DocumentProvider(self._storage,self._app,contract='compose.json/1',gate='eligible')
        if owner!=self._api.owner:
            self._api.close();raise ValueError('different owner')
        self._owner=owner
    @property
    def owner(self):return self._owner
    @contextmanager
    def _exclusive(self):
        check(self._lock.acquire(blocking=False),'session busy')
        try:
            check(not self._closed,'session closed')
            yield
        finally:self._lock.release()
    def close(self):
        check(self._lock.acquire(blocking=False),'session busy')
        try:
            if not self._closed:self._closed=True;self._api.close()
        finally:self._lock.release()
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
    def _inspect(self,id):
        r=self._api.inspect(id);b,pin=self._app.prepare(r)
        return {**r,'pin':pin,'bundle':b}
    def state(self):
        with self._exclusive():return self._api.state()
    def history(self):
        with self._exclusive():return self._api._request('history',_history_check=self._app.prepare)
    def evidence(self,id):
        with self._exclusive():return self._inspect(id)['bundle']
    def inspect(self,id):
        with self._exclusive():return self._inspect(id)
    def recover(self,id,action,key):
        with self._exclusive():
            h=self._inspect(id)
            check(action in ('adopt','undo')and type(key)is str and key and h['owner']==self.owner and h['id']==id and h.get('requests',{}).get(action)==key and h.get(action),'no matching confirmed receipt')
            if action=='undo':check(h['undo']['parent']==h['adopt']['id'],'wrong parent')
            return h[action]
    def approve(self,id,index,key):
        with self._exclusive():
            self._storage.allow_write()
            self._inspect(id)
            return self._api._request('approveKeyed',id,index,key,_receipt=True)
    def undo(self,id,key,parent):
        with self._exclusive():
            self._storage.allow_write()
            self._inspect(id)
            return self._api._request('undoKeyed',id,key,parent,_receipt=True)
    def update(self,edit):
        with self._exclusive():
            self._storage.allow_write()
            return self._api.update(edit)

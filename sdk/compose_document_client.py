"""Native Python decisions for a cooperating Compose JSON document.

Consume saved eligible projections or record trusted native Python direct
draft evaluations. Never execute, translate or replay JavaScript policies.
Both paths use the ordinary application-owned document journal.
"""
import copy,hashlib,json,re,threading
from contextlib import contextmanager
if __package__:
    from .janus_codec import _check as check,_num as num,MAX
    from .janus_document import DocumentProvider
else:
    from janus_codec import _check as check,_num as num,MAX
    from janus_document import DocumentProvider

def _canonical_legacy(value,depth=0):
    """Exact Compose JS canonical encoding for the supported JSON subset."""
    check(depth<=48,'document nested too deeply')
    if value is None or type(value)is bool or type(value)is int and abs(value)<=MAX:
        return json.dumps(value,separators=(',',':'))
    if type(value)is str:
        value.encode('utf-8')
        return json.dumps(value,ensure_ascii=False,separators=(',',':'))
    if type(value)is list:
        return '['+','.join(_canonical_legacy(v,depth+1)for v in value)+']'
    check(type(value)is dict and all(type(k)is str and bool(k) and all(32<=ord(c)<=126 for c in k)for k in value),
          'use simple JSON values and printable ASCII keys')
    return '{'+','.join(_canonical_legacy(k)+':'+_canonical_legacy(value[k],depth+1)for k in sorted(value))+'}'

class _SnapshotBudgetExceeded(Exception):
    pass

# Bound temporary copied containers/slots independently of serialized size.
# Small compact records otherwise inflate a few MiB of JSON into many MiB
# of new Python objects. On budget exhaustion retain the original encoder.
_CANONICAL_COPY_SLOTS=32768

def _reserve_snapshot(value,budget):
    budget[0]-=len(value)
    if budget[0]<0:
        raise _SnapshotBudgetExceeded()

def _canonical_snapshot(value,depth,budget):
    check(depth<=48,'document nested too deeply')
    if value is None or type(value)is bool or type(value)is int and abs(value)<=MAX:
        return value
    if type(value)is str:
        value.encode('utf-8')
        return value
    if type(value)is list:
        _reserve_snapshot(value,budget)
        return [_canonical_snapshot(v,depth+1,budget) for v in value]
    check(type(value)is dict and all(type(k)is str and bool(k) and all(32<=ord(c)<=126 for c in k)for k in value),
          'use simple JSON values and printable ASCII keys')
    _reserve_snapshot(value,budget)
    return {k:_canonical_snapshot(value[k],depth+1,budget) for k in sorted(value)}

def canonical(value,depth=0):
    """Exact Compose JS canonical encoding for the supported JSON subset."""
    try:
        snapshot=_canonical_snapshot(value,depth,[_CANONICAL_COPY_SLOTS-1])
    except _SnapshotBudgetExceeded:
        # Leave the exception handler before legacy encoding so the partial
        # snapshot and traceback can be released. Real errors propagate.
        pass
    else:
        return json.dumps(snapshot,ensure_ascii=False,separators=(',',':'))
    return _canonical_legacy(value,depth)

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

# A native direct-draft archive contains recorded application evaluations,
# not executable or replayable JavaScript. Existing Compose receipts still
# bind the complete immutable bundle and exact state before adoption.
_NATIVE_DRAFT_ENGINE='compose.native-python-drafts/1'
_NATIVE_METRIC_RESERVED={'strategy','eligible','excess','changed','effect'}
def _native_name(x):
    return type(x)is str and re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{0,63}',x) is not None
def _native_policy(x):
    return type(x)is str and 1<=len(x)<=128 and all(32<=ord(c)<=126 for c in x)
def _native_metrics(metrics,metric,maximum):
    check(type(metrics)is dict and 1<=len(metrics)<=32 and all(_native_name(k) and k not in _NATIVE_METRIC_RESERVED and type(v)is int and abs(v)<=MAX for k,v in metrics.items()) and metric in metrics and set(maximum)<=set(metrics),'invalid native draft metrics')
    return metrics
def _native_variant(label,draft,metrics,spec):
    maximum=spec['maximum'];metric=spec['metric']
    _native_metrics(metrics,metric,maximum)
    excess={k:metrics[k]-v for k,v in maximum.items() if metrics[k]>v}
    check(all(v<=MAX for v in excess.values()),'native draft limit excess outside safe range')
    changed=digest(draft)!=digest(spec['base'][spec['write']])
    return dict(label=label,metrics=metrics,draft=draft,excess=excess,changed=changed,eligible=changed and not excess)
def _native_spec(spec):
    check(type(spec)is dict and set(spec)=={'engine','schema','write','metric','order','maximum','names','base','policyIdentity'} and spec['engine']==_NATIVE_DRAFT_ENGINE and spec['schema']=='compose.json/1','invalid native draft evidence')
    base,write,metric,names,maximum=spec['base'],spec['write'],spec['metric'],spec['names'],spec['maximum']
    check(type(base)is dict and num(base.get('revision')) and '_janus' not in base and _native_name(write) and write!='revision' and write in base and _native_name(metric) and metric not in _NATIVE_METRIC_RESERVED and spec['order'] in ('min','max') and _native_policy(spec['policyIdentity']),'invalid native draft plan')
    check(type(names)is list and 1<=len(names)<=64 and all(_native_name(n) and n!='current' for n in names) and len(set(names))==len(names),'invalid native draft names')
    check(type(maximum)is dict and len(maximum)<=32 and all(_native_name(k) and k not in _NATIVE_METRIC_RESERVED and type(v)is int and abs(v)<=MAX for k,v in maximum.items()),'invalid native draft limits')
def _validate_native_bundle(bundle):
    spec=bundle['spec']
    if spec.get('engine')!=_NATIVE_DRAFT_ENGINE:return
    _native_spec(spec)
    check(type(bundle)is dict and set(bundle)=={'spec','scope','variants'} and bundle['scope']==digest(spec),'invalid native draft evidence scope')
    variants=bundle['variants'];labels=['current',*spec['names']]
    check(type(variants)is list and len(variants)==len(labels),'invalid native draft variants')
    for v,label in zip(variants,labels):
        check(type(v)is dict and set(v)=={'label','metrics','draft','excess','changed','eligible'} and v['label']==label,'invalid native draft variant')
        expected=_native_variant(label,v['draft'],v['metrics'],spec)
        check(digest(v)==digest(expected),'invalid native draft variant evidence')
    check(digest(variants[0]['draft'])==digest(spec['base'][spec['write']]),'invalid current native draft')

def _native_bundle(state,write,propose,score,*,metric,order='max',maximum=None,policy_id):
    # Callbacks get independent plain JSON copies. They must be trusted and
    # synchronous, and own their deterministic policy/units and side effects.
    from inspect import isawaitable,iscoroutine
    def call(fn,arg):
        check(callable(fn),'expected native draft callback')
        result=fn(copy.deepcopy(arg))
        if isawaitable(result):
            if iscoroutine(result):result.close()
            raise ValueError('native draft callbacks must be synchronous')
        return result
    base=json.loads(canonical(state));maximum=copy.deepcopy({} if maximum is None else maximum)
    # Validate mode before invoking application callbacks.
    spec=dict(engine=_NATIVE_DRAFT_ENGINE,schema='compose.json/1',write=write,metric=metric,order=order,maximum=maximum,names=['placeholder'],base=base,policyIdentity=policy_id)
    _native_spec(spec)
    proposals=call(propose,base)
    check(type(proposals)is dict,'expected named native draft proposals')
    spec['names']=list(proposals);_native_spec(spec)
    proposals={k:json.loads(canonical(v)) for k,v in proposals.items()}
    variants=[]
    for label,draft in [('current',base[write]),*proposals.items()]:
        draft=json.loads(canonical(draft))
        metrics=_native_metrics(call(score,{**base,write:draft}),metric,maximum)
        metrics=json.loads(canonical(metrics))
        variants.append(_native_variant(label,draft,metrics,spec))
    bundle=dict(spec=spec,scope=digest(spec),variants=variants)
    _validate_native_bundle(bundle)
    return bundle

def _publish_native_drafts(engine,app,write,propose,score,**options):
    bundle=_native_bundle(engine.state(),write,propose,score,**options)
    pin=digest(bundle);app.active=dict(bundle=bundle,index=None,pin=pin,quotes=quote_bundle(bundle),base=digest(bundle['spec']['base']))
    choices=[dict(pin=pin,index=i)for i,_ in enumerate(bundle['variants'])]
    choices[0]['bundle']=bundle
    result=engine.review(choices,bundle['spec']['metric'],bundle['spec']['order'])
    return {**result,'pin':pin,'maximum':bundle['spec']['maximum'],'reused':[],'evidenceKind':_NATIVE_DRAFT_ENGINE}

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
        _validate_native_bundle(bundle)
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
    """Borrow or explicitly enroll an owner; native drafts use trusted callbacks."""
    def __init__(self,storage,*,owner=None,create=False):
        check(type(create)is bool and (owner is None if create else type(owner)is str and bool(owner)),'enroll or supply original owner')
        self._lock=threading.Lock();self._closed=False
        self._storage=_Storage(storage);self._app=_Application()
        self._api=DocumentProvider(self._storage,self._app,contract='compose.json/1',gate='eligible',create=create)
        if not create and owner!=self._api.owner:
            self._api.close();raise ValueError('different owner')
        self._owner=self._api.owner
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
    def compare_drafts(self,write,propose,score,*,metric,order='max',maximum=None,policy_id):
        with self._exclusive():
            self._storage.allow_write()
            # Use the same detached staging boundary as the async provider,
            # retaining the exact opaque original storage snapshot for CAS.
            if __package__:from .janus_async_document import _Stage
            else:from janus_async_document import _Stage
            prior=self._storage.read();self._api.verify(prior);stage=_Stage(prior)
            with DocumentProvider(stage,self._app,contract='compose.json/1',gate='eligible',_staged_journal=stage.borrow_reviews) as engine:
                result=_publish_native_drafts(engine,self._app,write,propose,score,metric=metric,order=order,maximum=maximum,policy_id=policy_id)
            check(stage.next is not None,'missing staged native draft review')
            check(self._storage.commit(prior,stage.next) is True,'document changed; reopen and inspect before another decision')
            return result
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

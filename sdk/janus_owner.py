"""Native Python callbacks over one local SQLite owner. No Node dependency on a Python project."""
import hashlib,json,os,sqlite3,uuid,types,copy,shutil,contextlib,subprocess
from pathlib import Path
if __package__:
    from .janus_codec import _num as num,_hash as digest,_raw as raw,_check as check,MAX
else:
    from janus_codec import _num as num,_hash as digest,_raw as raw,_check as check,MAX

def read(p):return json.loads(Path(p).read_bytes())
def sha(b):return hashlib.sha256(b).hexdigest()
def conn(root,mode='rw'):
    return sqlite3.connect((Path(root)/'app.db').resolve().as_uri()+'?mode='+mode,uri=True,timeout=1.5)
def binding(db):
    v=db.execute('SELECT binding FROM janus_binding').fetchall()
    check(len(v)==1,'ambiguous owner')
    return v[0][0]
def is_local(root):
    ident=read(Path(root)/'identity.json')
    if ident.get('runtime')=='python':return True
    if ident['spec']['store']!='sqlite':return False
    with contextlib.closing(conn(root,'ro'))as db:return binding(db)!=digest(ident)

def callbacks(source):
    app=types.ModuleType('janus_application')
    exec(compile(source,'<project adapter>','exec'),app.__dict__)
    for name in ('view','quote','apply','undo'):check(callable(getattr(app,name,None)),'missing '+name)
    return app

def register(root,spec_file,seed):
    root,seed=Path(root),Path(seed)
    spec=read(spec_file)
    check(spec['store']=='sqlite' and spec['app'].endswith('.py') and spec.get('gate') and spec.get('clock'),'expected Python SQLite spec')
    source=(Path(spec_file).parent/spec['app']).read_bytes()
    callbacks(source)
    check(seed.is_file()and all(not Path(str(seed)+x).exists()for x in ('-wal','-journal')),'use a closed, checkpointed seed')
    identity=dict(v=1,owner=str(uuid.uuid4()),spec=spec,source=sha(source),runtime='python')
    root.mkdir(mode=0o700)
    (root/'app.py').write_bytes(source)
    shutil.copyfile(seed,root/'app.db')
    with contextlib.closing(conn(root))as db,db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE janus_binding(binding TEXT PRIMARY KEY)')
        db.execute('CREATE TABLE janus_reviews(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
        db.execute('INSERT INTO janus_binding VALUES(?)',(digest(identity),))
    (root/'identity.json').write_bytes(raw(identity))
    return identity

def status(r):return 'reversed'if 'undo'in r else 'adopted'if 'adopt'in r else 'prepared'
def card(r):
    return dict(id=r['id'],prior=r['prior'],revision=r['plan']['base'],status=status(r),
                index=r.get('index'),receipt=(r.get('undo')or r.get('adopt')or{}).get('id'))
def result(r,changed=False):
    return dict(**card(r),changed=changed,delta=r.get('delta'),metric=r['metric'],
                order=r['order'],winner=r['winner'],quotes=r['plan']['quotes'])
def changes(a,b):
    items=[]
    for x,y in zip(a['plan']['quotes'],b['plan']['quotes'],strict=True):
        diff={k:y[k]-v for k,v in x.items()if type(v)is int and type(y.get(k))is int and y[k]!=v}
        left=x.get('steps',[]);right=y.get('steps',[])
        first=None
        for i in range(max(len(left),len(right))):
            u=left[i]if i<len(left)else None
            v=right[i]if i<len(right)else None
            if raw(u)!=raw(v):
                first={'event':i+1,'from':u,'to':v}
                break
        items.append(dict(changes=diff,first=first))
    return dict(previousWinner=a['winner'],byIndex=items)

def export(folder,r,owner,clock):
    root=Path(folder)
    root.mkdir(mode=0o700)
    def write(name,obj):
        with (root/(r['id']+'.'+name)).open('xb')as f:
            f.write(b'JH1\n'+digest(obj).encode()+b'\n'+raw(obj)+b'\n')
    write('plan',r['plan'])
    if 'adopt'in r:write('apply',dict(id=r['id'],index=r['index']))
    if 'undo'in r:write('undo',dict(id=r['id'],parent=r['adopt']['id']))
    info=dict(id=r['id'],info=dict(owner=owner,clock=clock,windowed=False),receipts=[r[k]for k in ('adopt','undo')if k in r])
    (root/'receipts.json').write_text(json.dumps(info,separators=(',',':')))
    return card(r)

def switched(identity,source):
    return digest(dict(root=digest(identity),runtime='python',adapter=sha(source)))
def load_transfer(db,ident,current):
    row=db.execute('SELECT code FROM janus_ownership ORDER BY rowid DESC LIMIT 1').fetchone()
    check(row and row[0]and switched(ident,row[0])==current,'owner binding mismatch')
    return row[0]

class Owner:
    def __init__(self,root):
        root=Path(root)
        ident=read(root/'identity.json')
        check((ident['v']==1 or (ident['v']==2 and ident['origin']['format']=='recheck/1'))and ident['spec']['store']=='sqlite','unsupported store')
        self.owner,self.spec=ident['owner'],ident['spec']
        self.clock,self.gate=self.spec['clock'],self.spec['gate']
        self.db=db=conn(root)
        try:
            db.execute('PRAGMA synchronous=FULL')
            self.bound=binding(db)
            if ident.get('runtime')=='python':
                source=(root/'app.py').read_bytes()
                check(self.bound==digest(ident)and sha(source)==ident['source'],'changed adapter or wrong owner')
            else:source=load_transfer(db,ident,self.bound)
            self.archive=[]
            if ident['v']==2:
                self.archive=[json.loads(body)for body, in db.execute('SELECT body FROM janus_archive ORDER BY rowid')]
                check(len(self.archive)==ident['origin']['count']and digest([digest(r)for r in self.archive])==ident['origin']['anchor'],'incomplete imported history')
            self.app=callbacks(source)
        except BaseException:
            db.close()
            raise
    def close(self):self.db.close()
    def callback(self,fn,*args):
        def guard(op,*_):
            return sqlite3.SQLITE_DENY if op in (sqlite3.SQLITE_TRANSACTION,sqlite3.SQLITE_SAVEPOINT,sqlite3.SQLITE_ATTACH,sqlite3.SQLITE_DETACH,sqlite3.SQLITE_PRAGMA)else sqlite3.SQLITE_OK
        self.db.set_authorizer(guard)
        try:return fn(self.db,*args)
        finally:self.db.set_authorizer(None)
    def read(self,fn,*args):
        self.db.execute('PRAGMA query_only=ON')
        try:return self.callback(fn,*args)
        finally:self.db.execute('PRAGMA query_only=OFF')
    def view(self):
        v=self.read(self.app.view)
        check(num(v[self.clock]),'invalid revision')
        return json.loads(raw(v))
    def quote(self,x):
        q=self.read(self.app.quote,copy.deepcopy(x))
        check(type(q)is dict and type(q.get(self.gate))is bool,'missing eligibility')
        return json.loads(raw(q))
    def get(self,id=None):
        row=self.db.execute('SELECT body FROM janus_reviews ORDER BY rowid DESC LIMIT 1').fetchone()if id is None else self.db.execute('SELECT body FROM janus_reviews WHERE id=?',(id,)).fetchone()
        if not row:return None
        r=json.loads(row[0])
        check(r['plan']['owner']==self.owner and digest(r['plan'])==r['id']and(id is None or id==r['id']),'damaged decision')
        return r
    def create(self,inputs,metric,order,prior,parent=None):
        check(type(inputs)is list and 1<=len(inputs)<=256 and len(raw(inputs))<=240000,'invalid alternatives')
        check(type(metric)is str and metric and order in ('min','max'),'expected metric and min or max')
        before=self.view()
        xs=json.loads(raw(inputs))
        for x in xs:
            check(type(x)is dict,'expected choice object')
            for k,choices in self.spec.get('fields',{}).items():
                v=x.get(k)
                check((type(v)is int and choices[0]<=v<=choices[1])if type(choices[0])is int else v in choices,'invalid '+k)
        quotes=[self.quote(x)for x in xs]
        allowed=[i for i,q in enumerate(quotes)if q[self.gate]]
        check(all(type(quotes[i].get(metric))is int for i in allowed),'expected integer metric')
        winner=(min if order=='min'else max)(allowed,key=lambda i:quotes[i][metric],default=None)
        plan=dict(v=1,kind='decision',owner=self.owner,nonce=uuid.uuid4().hex,generation=None,
                  base=before[self.clock],inputs=xs,quotes=quotes)
        r=dict(id=digest(plan),prior=prior,metric=metric,order=order,winner=winner,plan=plan,before=before)
        if parent:r['delta']=changes(parent,r)
        self.db.execute('INSERT INTO janus_reviews VALUES(?,?)',(r['id'],json.dumps(r,separators=(',',':'))))
        return result(r,parent is not None)
    def request(self,op,*args,native=None):
        if op in ('approveKeyed','undoKeyed'):
            check(len(args)==3,'expected three arguments')
            def valid(k):return type(k)is str and 0<len(k)<=128 and k.isascii()
            if op=='approveKeyed':
                check(valid(args[2]),'invalid request key')
                native=dict(key=args[2])
                op,args='approve',args[:2]
            else:
                check(valid(args[1])and valid(args[2]),'invalid undo key or parent')
                native=dict(key=args[1],parent=args[2])
                op,args='undo',args[:1]
        arities={'state':(0,),'history':(0,),'review':(2,3),'resume':(0,),'inspect':(1,),
                 'approve':(2,),'undo':(1,),'exportReview':(2,)}
        check(len(args)in arities.get(op,()),'invalid operation or arity')
        with self.db:
            write=op in ('review','approve','undo','resume')
            self.db.execute('BEGIN IMMEDIATE'if write else 'BEGIN')
            check(binding(self.db)==self.bound,'owner changed, reopen project')
            if op=='state':return self.view()
            if op=='history':
                rows=[json.loads(body)for body, in self.db.execute('SELECT body FROM janus_reviews ORDER BY rowid')]
                entries=[copy.deepcopy(row['card'])for row in self.archive]
                for j,item in enumerate(rows):
                    superseded=status(item)=='prepared'and j<len(rows)-1
                    winner=item['winner']
                    metric=item['metric']
                    entries.append(dict(**card(item),superseded=superseded,displayStatus='superseded'if superseded else status(item),
                        winner=winner,metric=metric,order=item['order'],value=None if winner is None else item['plan']['quotes'][winner][metric]))
                return entries
            tail=self.archive[-1]if self.archive else None
            if tail and op=='resume'and not self.get():
                h=self.create(tail['details']['inputs'],'score','max',tail['card']['id'])
                return dict(h,changed=True)
            if tail and args and op!='review':
                old=next((row for row in self.archive if row['card']['id']==args[0]),None)
                if old:
                    check(op=='inspect','archived approval cannot authorize a new action')
                    return copy.deepcopy(old['details'])
            if op=='review':
                latest=self.get()
                return self.create(args[0],args[1],args[2]if len(args)>2 else 'max',latest['id']if latest else tail and tail['card']['id'])
            if args:check(type(args[0])is str,'decision id required')
            r=self.get(args[0]if args else None)
            check(r,'unknown decision')
            if native is not None:
                if op=='inspect':
                    return dict(**result(r),inputs=r['plan']['inputs'],adopt=r.get('adopt'),undo=r.get('undo'),keys=r.get('native',{}))
                check(op in ('approve','undo'),'unexpected native action')
                action='adopt'if op=='approve'else'undo'
                keys=r.setdefault('native',{})
                if action in r:check(keys.get(action)==native['key'],'already decided by another request')
                if action=='undo':check(keys.get('adopt')==native.get('parent')and native.get('parent'),'wrong approval')
                check(keys.get('adopt')!=native['key']or action=='adopt','key reused')
                keys[action]=native['key']
                if status(r)=='prepared':
                    check(self.get()['id']==r['id']and raw(self.view())==raw(r['before']),'review changed, recompare')
            if op=='inspect':return dict(**result(r),owner=self.owner,**({'requests':r['native']}if 'native'in r else {}),inputs=r['plan']['inputs'],before=r['before'],adopt=r.get('adopt'),undo=r.get('undo'))
            if op=='exportReview':return export(args[1],r,self.owner,self.clock)
            p=r['plan']
            if op in ('resume','approve')and status(r)=='prepared':
                latest=self.get()
                if latest['id']!=r['id']:return result(latest,True)
                if raw(self.view())!=raw(r['before']):return self.create(p['inputs'],r['metric'],r['order'],r['id'],r)
            if op=='resume':return result(r)
            undo=op=='undo'
            if undo:
                check('adopt'in r,'nothing committed')
                if 'undo'in r:return result(r)
                check(raw(self.view())==raw(r['adopt']['state']),'later changes prevent undo')
                choice=quote=None
                self.callback(self.app.undo)
            else:
                i=args[1]
                check(num(i)and i<len(p['quotes'])and p['quotes'][i][self.gate],'ineligible selection')
                if 'adopt'in r:
                    check(i==r['index'],'different selection')
                    return result(r)
                choice,quote=p['inputs'][i],p['quotes'][i]
                check(raw(self.quote(choice))==raw(quote),'projection changed')
                self.callback(self.app.apply,copy.deepcopy(choice))
                r['index']=i
            base=p['base']+int(undo)
            check(self.db.in_transaction,'adapter must not control transactions')
            state=self.view()
            check(state[self.clock]==base+1,'expected exactly one revision')
            if undo:check(raw(state)==raw({**r['before'],self.clock:base+1}),'undo did not restore application view')
            event=dict(id=uuid.uuid4().hex,key=('hu'if undo else'ha')+r['id'][:30],base=base,state=state,
                       input=choice,quote=quote,parent=r['adopt']['id']if undo else None)
            raw(event)
            r['undo'if undo else'adopt']=event
            self.db.execute('UPDATE janus_reviews SET body=? WHERE id=?',(json.dumps(r,separators=(',',':')),r['id']))
            return result(r)

def migrate(project,adapter):
    """One-store, explicit handoff. The original registration stays in place."""
    root=Path(project).resolve()
    ident=read(root/'identity.json')
    check(ident.get('runtime')is None and ident['spec']['store']=='sqlite','requires an original Node SQLite project')
    check(sha((root/'app.mjs').read_bytes())==ident['source'],'changed Node adapter')
    back=str(adapter)=='--back'
    with contextlib.closing(conn(root))as db,db:
        db.execute('BEGIN IMMEDIATE')
        baseline=digest(ident)
        current=binding(db)
        check((current!=baseline)==back,'wrong migration direction')
        row=db.execute('SELECT body FROM janus_reviews ORDER BY rowid DESC LIMIT 1').fetchone()
        check(not row or status(json.loads(row[0]))!='prepared','finish the current review before switching owners')
        source=load_transfer(db,ident,current)if back else Path(adapter).read_bytes()
        db.execute('PRAGMA query_only=ON')
        try:view=callbacks(source).view(db)
        finally:db.execute('PRAGMA query_only=OFF')
        node=json.loads(subprocess.check_output(['node','--disable-warning=ExperimentalWarning',
               str(Path(__file__).with_name('owner_view.mjs')),str(root)],timeout=15))
        check(raw(view)==raw(node),'different application view')
        next_binding=baseline if back else switched(ident,source)
        db.execute('CREATE TABLE IF NOT EXISTS janus_ownership(runtime TEXT,revision INTEGER,binding TEXT,code BLOB)')
        runtime='node'if back else'python'
        revision=view[ident['spec']['clock']]
        db.execute('INSERT INTO janus_ownership VALUES(?,?,?,?)',(runtime,revision,next_binding,None if back else source))
        check(db.execute('UPDATE janus_binding SET binding=? WHERE binding=?',(next_binding,current)).rowcount==1,'stale binding')
        return dict(owner=ident['owner'],runtime=runtime,revision=revision,binding=next_binding)


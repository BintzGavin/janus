"""One CLI for the two local Compose providers. No transport selection or retries."""
import contextlib,json,os,sqlite3,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0,str(ROOT))
if __package__:
    from .janus import VERSION
else:
    from janus import VERSION
if __package__:
    from .janus_compose import Session
else:
    from janus_compose import Session
if __package__:
    from .compose_model import require,freeze,evaluate,quote,module,digest,epoch,encode,worker_count
else:
    from compose_model import require,freeze,evaluate,quote,module,digest,epoch,encode,worker_count
HELP="""Janus Compose   •   compare trusted policies on one local draft
  janus compose start json DIR       new energy project and first review
  janus compose start sqlite DIR     new repair project and first review
  preview STORE FILE PLAN            read-only trial on an existing app
  init STORE FILE PLAN PROJECT       enroll once and write a new descriptor
  attach STORE FILE PLAN PROJECT OWNER   reconnect to an existing Compose owner
  compare PROJECT [--fresh]          record another comparison
  compare PROJECT --stdin [--fresh]  read trusted inline JSON plan source
  extend PROJECT ID INDEX SUFFIXES_JSON  compare extensions of a saved branch
  extend PROJECT ID INDEX --stdin     read suffixes or inline policySources
  frontier PROJECT ID OBJECTIVES_JSON  compare saved metrics without rerunning
  diff PROJECT ID INDEX              inspect exact proposed change
  approve PROJECT ID INDEX KEY       explicit selection
  recover PROJECT ID adopt|undo KEY  look up a confirmed receipt
  undo PROJECT ID NEW_KEY APPROVAL_KEY
  history PROJECT | state PROJECT | replay PROJECT ID | export PROJECT ID
STORE is json or sqlite. PROJECT is project.json. Use --full for complete results.
--stdin is for existing JSON projects only (up to 240,000 UTF-8 bytes).
After a lost reply, recover using the same ID and key. Never resend automatically."""
def read(p):return json.loads(Path(p).read_text())
STDIN_LIMIT=240_000
def stdin_json():
    data=sys.stdin.buffer.read(STDIN_LIMIT+1)
    require(len(data)<=STDIN_LIMIT,'stdin JSON exceeds 240,000 bytes')
    require(data,'expected JSON on stdin')
    def pairs(items):
        out={}
        for k,v in items:
            require(k not in out,'duplicate JSON key in stdin')
            out[k]=v
        return out
    def constant(_):raise ValueError('expected finite JSON values on stdin')
    value=json.loads(data.decode('utf-8'),object_pairs_hook=pairs,parse_constant=constant)
    stack=[(value,0)]
    while stack:
        item,depth=stack.pop()
        require(depth<=32,'stdin JSON nested too deeply')
        if type(item)is dict:stack.extend((v,depth+1)for v in item.values())
        elif type(item)is list:stack.extend((v,depth+1)for v in item)
    return value
def plans(cfg):
    plan=Path(cfg['plan'])
    spec=read(plan)
    require(spec['schema']=='compose.sqlite/1' and type(spec['policies'])is list,'expected compose.sqlite/1')
    require('routes' not in spec or type(spec['routes'])is list,'expected explicit routes array')
    require('prefixReuse' not in spec,'prefixReuse is available only for pure JSON routes')
    workers=worker_count(spec['workers']) if 'workers' in spec else None
    return plan.parent/spec['app'],[plan.parent/file for file in spec['policies']],spec.get('routes'),workers
def sql(cfg,op,args,fresh):
    path=Path(cfg['file'])
    mode='ro' if op in ('preview','attach','recover','history','diff','state','replay','export','frontier')else 'rw'
    with contextlib.closing(sqlite3.connect(path.as_uri()+'?mode='+mode,uri=True))as db:
        require(db.execute('PRAGMA journal_mode').fetchone()[0]=='delete','expected SQLite delete journal')
        if mode=='rw':db.execute('PRAGMA synchronous=FULL')
        if op in ('preview','init','attach'):
            app,files,routes,workers=plans(cfg)
            require(type(epoch(db)) is int and epoch(db)>=0,'expected epoch row 1 and nonnegative revision')
            frozen=freeze(db,app,files,routes=routes)
            if op=='preview':
                execution={} if workers is not None else None
                b=evaluate(frozen,workers=1 if workers is None else workers,execution=execution)
                qs=[quote(v)for v in b['variants']]
                choices=[i for i,q in enumerate(qs)if q['ok_for_adoption']]
                winner=(min if b['order']=='min'else max)(choices,key=lambda i:qs[i][b['metric']],default=None)
                return dict(pin=digest(b),revision=b['revision'],metric=b['metric'],order=b['order'],maximum=b.get('maximum',{}),quotes=qs,winner=winner,**(dict(execution=execution) if execution is not None else {}))
            cfg=dict(cfg,app=str(app.resolve()),adapter=digest(frozen['app']))
            if op=='init':
                require(not db.execute("SELECT 1 FROM sqlite_schema WHERE name GLOB 'janus_*' OR name GLOB 'trial_*'").fetchone(),'existing metadata, inspect and attach with original owner')
        app=Path(cfg['app'])
        require(digest(app.read_text())==cfg['adapter'],'restore the original SQLite app module')
        with contextlib.closing(Session(db,app,owner=cfg.get('owner'),create=op=='init')) as s:
            if op in ('init','attach'):return dict(cfg,owner=s.owner)
            if op=='compare':
                target,files,routes,workers=plans(cfg)
                require(target.resolve()==app,'plan changed application')
                prior=None if fresh else next(iter(s.history()[::-1]),{}).get('id')
                return s.compare(files,routes=routes,reuse=prior,workers=workers)
            if op=='export':return s.evidence(*args)
            if op=='replay':return dict(id=args[0],matches=True,pin=digest(s.evidence(*args,rerun=True)))
            if op=='diff':
                b=s.evidence(args[0])
                return dict(pin=digest(b),index=args[1],maximum=b.get("maximum",{}),**b['variants'][args[1]])
            return getattr(s,op)(*args)
def run(cfg,op,args=(),fresh=False,*,inline_plan=None):
    require(cfg['schema']=='compose.project/1'and cfg['store']in ('json','sqlite'),'expected Compose project')
    require(inline_plan is None or cfg['store']=='json'and op=='compare'and type(inline_plan)is dict,'inline plans require an existing JSON comparison')
    if cfg['store']=='sqlite':return sql(cfg,op,args,fresh)
    if op in ('preview','init','attach','compare'):
        require('workers' not in (read(cfg['plan'])if inline_plan is None else inline_plan),'workers is available only for SQLite routes')
    req=dict(cfg=cfg,op=op,args=args,fresh=fresh)
    # Preserve declaration order of direct plan policies. The existing
    # filename and suffix requests deliberately retain their old encoding.
    if inline_plan is not None:
        req['inlinePlan']=inline_plan
        transport=json.dumps(req,ensure_ascii=True,allow_nan=False,separators=(',',':'))
    else:transport=encode(req)
    p=subprocess.run(['node',ROOT/'compose_node.mjs'],input=transport,capture_output=True,text=True)
    require(p.returncode==0,p.stderr.strip()or 'Node reply unavailable')
    return json.loads(p.stdout)
def setup(store,file,plan,project,owner=None):
    require(not os.path.lexists(project),'use a new descriptor path')
    cfg=dict(schema='compose.project/1',file=str(Path(file).resolve(strict=True)),plan=str(Path(plan).resolve(strict=True)),store=store)
    if owner is not None:
        require(bool(owner),'supply original trusted owner')
        cfg['owner']=owner
    with Path(project).open('x')as out:
        cfg=run(cfg,'attach'if owner is not None else 'init')
        out.write(encode(cfg)+'\n');out.flush();os.fsync(out.fileno())
    return cfg
def start(store,directory):
    root=Path(directory)
    require(store in ('json','sqlite'),'choose json or sqlite')
    root.mkdir(mode=0o700)
    for name,text in read(ROOT/'compose_examples.json')[store].items():
        (root/name).write_text(text)
    file=root/'state.json'
    if store=='sqlite':
        file=root/'state.db'
        with contextlib.closing(sqlite3.connect(file))as db:
            db.executescript('CREATE TABLE epoch(id INTEGER PRIMARY KEY,revision INTEGER);INSERT INTO epoch VALUES(1,0)')
            with db:module((root/'app.py').read_text()).seed(db,41)
    project=root/'project.json'
    cfg=setup(store,file,root/'plan.json',project)
    return dict(project=str(project),**run(cfg,'compare'))
def short(r,op):
    if op in ('init','attach'):return dict(store=r['store'],owner=r['owner'])
    if op in ('start','preview','compare','extend'):
        metric=r['metric']
        limits=r['maximum']
        seen={}
        def row(i,q):
            outcome=q.get('outcome',q['effect'])
            first=seen.setdefault(outcome,i)
            ok=q.get('eligible',q.get('ok_for_adoption'))
            reason='unchanged' if not q['changed'] else 'eligible' if ok else 'over limit' if any(q[k]>n for k,n in limits.items()) else 'app veto'
            return [i,q['strategy'],q[metric],q[metric]-r['quotes'][0][metric],*(q[k]for k in limits),reason,first if first!=i else None]
        why='no eligible change' if r['winner'] is None else r['order']+' '+metric+' among eligible changes, first in a tie'
        return dict(**{k:r[k]for k in ('project','id','pin','revision','metric','order','winner','reused','execution','extension')if k in r},
                    maximum=limits,selection=why,columns=['index','strategy','value','delta',*limits,'status','sameAs'],rows=[row(i,q)for i,q in enumerate(r['quotes'])])
    if op in ('recover','approve','undo'):
        return dict(id=r['id'],revision=r['state']['revision'],stateHash=digest(r['state']),input=r['input'],parent=r['parent'])
    return r
def main(argv):
    if not argv or argv[0] in ('help','--help','-h'):return print(HELP)
    op,*args=argv
    opts={a for a in args if a.startswith('--')}
    args=[a for a in args if a not in opts]
    sizes=dict(version=0,start=2,preview=3,init=4,attach=5,compare=1,extend=4,frontier=3,diff=3,approve=4,recover=4,undo=4,history=1,state=1,replay=2,export=2)
    if op=='extend'and '--stdin'in opts:sizes['extend']=3
    allowed={'--full','--fresh','--stdin'}if op=='compare'else{'--full','--stdin'}if op=='extend'else{'--full'}
    require(len(args)==sizes.get(op)and opts<=allowed,'see janus compose help')
    if op=='version':r=dict(version=VERSION,project='compose.project/1',providers=['json','sqlite'])
    elif op=='start':r=start(*args)
    elif op=='preview':
        store,file,plan=args
        r=run(dict(schema='compose.project/1',store=store,file=str(Path(file).resolve(strict=True)),plan=str(Path(plan).resolve(strict=True))),op)
    elif op in ('init','attach'):r=setup(*args)
    else:
        project,*rest=args
        if op in ('approve','diff','extend'):
            require(rest[1].isascii() and rest[1].isdigit(),'use a nonnegative index')
            rest[1]=int(rest[1])
        if op=='frontier':rest[1]=read(rest[1])
        if op=='extend'and '--stdin'not in opts:
            file=Path(rest[2])
            request=read(file)
            if type(request)is dict:
                require(set(request)=={'routes','policies'} and type(request['policies'])is dict and all(type(p)is str and p for p in request['policies'].values()),'expected routes and policy paths')
                request['policies']={k:str(file.parent/p)for k,p in request['policies'].items()}
            rest[2]=request
        cfg=read(project)
        require(cfg.get('owner'),'expected original owner')
        inline_plan=None
        if '--stdin'in opts:
            require(cfg.get('schema')=='compose.project/1'and cfg.get('store')=='json','stdin requires an existing JSON Compose project')
            payload=stdin_json()
            if op=='compare':
                require(type(payload)is dict,'expected an inline Compose plan object on stdin')
                inline_plan=payload
            else:
                require(type(payload)is list or type(payload)is dict and set(payload)=={'routes','policySources'} and type(payload['policySources'])is dict and all(type(p)is str and p for p in payload['policySources'].values()),'expected suffix routes or routes and policySources on stdin')
                rest.append(payload)
        r=run(cfg,op,rest,'--fresh'in opts,inline_plan=inline_plan)
    print(encode(r if '--full'in opts else short(r,op)))
if __name__=='__main__':
    os.umask(0o077)
    try:main(sys.argv[1:])
    except Exception as e:
        op=sys.argv[1] if len(sys.argv)>1 else ''
        detail={'error':str(e)}
        if op in ('approve','undo'):detail['next']='If outcome is uncertain, recover with the original project, review, action and request key before any further write.'
        if op in ('start','init','attach'):detail['next']='Inspect the data and any partial descriptor. Never repeat enrollment to discover an owner.'
        print(encode(detail),file=sys.stderr);sys.exit(1)

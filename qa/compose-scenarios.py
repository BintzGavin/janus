#!/usr/bin/env python3
import contextlib,copy,importlib,json,os,pathlib,sqlite3,statistics,sys,tempfile,time
R=pathlib.Path(__file__).resolve().parents[1]
package=os.environ.get('JANUS_PYTHON_PACKAGE')
if package:
    api=importlib.import_module(package+'.janus_compose');model=importlib.import_module(package+'.compose_model')
else:
    sys.path.insert(0,str(R/'sdk'));api=importlib.import_module('janus_compose');model=importlib.import_module('compose_model')
Session,compare_scenarios,scenario_plan_pin=api.Session,api.compare_scenarios,api.scenario_plan_pin
APP='''tables=['limits','jobs']
write=['jobs']
metric='served'
order='max'
maximum={'overtime':0}
def score(db):
    cap=db.execute('SELECT capacity FROM limits WHERE id=1').fetchone()[0]
    served,spent,urgent=db.execute('SELECT COALESCE(SUM(priority),0),COALESCE(SUM(minutes),0),COALESCE(SUM(CASE WHEN priority>=10 THEN 1 ELSE 0 END),0) FROM jobs WHERE assigned=1').fetchone()
    critical=db.execute('SELECT COUNT(*) FROM jobs WHERE priority>=10').fetchone()[0]
    return dict(ok=not critical or urgent>0,served=served,overtime=max(0,spent-cap))
'''
def policy(mode):return f'''MODE={mode!r}
def run(db,app):
    cap=db.execute('SELECT capacity FROM limits WHERE id=1').fetchone()[0]
    left=cap-db.execute('SELECT COALESCE(SUM(minutes),0) FROM jobs WHERE assigned=1').fetchone()[0]
    order='minutes ASC,id ASC' if MODE=='cheap' else 'priority DESC,id ASC'
    rows=list(db.execute('SELECT id,minutes,priority FROM jobs WHERE assigned=0 ORDER BY '+order))
    for _ in range(3 if MODE=='aggressive' else 2):
        i=next((i for i,r in enumerate(rows) if MODE!='balanced' or r[1]<=left),None)
        if i is None:break
        job=rows.pop(i);db.execute('UPDATE jobs SET assigned=1 WHERE id=?',(job[0],));left-=job[1]
'''
CASES=[('normal',60,[(1,20,8),(2,20,6),(3,15,4),(4,10,2)]),('scarce',35,[(1,20,8),(2,20,6),(3,15,4),(4,10,2)]),('emergency',45,[(1,30,12),(2,20,7),(3,10,3),(4,10,1)]),('surge',50,[(1,30,10),(2,25,9),(3,20,7),(4,10,4),(5,5,1)])]
ROUTES=[['aggressive'],['balanced'],['cheap']]
SCHEMA='''CREATE TABLE epoch(id INTEGER PRIMARY KEY,revision INTEGER NOT NULL);
CREATE TABLE limits(id INTEGER PRIMARY KEY,capacity INTEGER NOT NULL);
CREATE TABLE jobs(id INTEGER PRIMARY KEY,minutes INTEGER NOT NULL,priority INTEGER NOT NULL,assigned INTEGER NOT NULL);
CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES('keep');'''
def fixture(cap,jobs,*,path=':memory:',readonly=False,revision=0):
    db=sqlite3.connect(path);db.executescript(SCHEMA)
    db.execute('INSERT INTO epoch VALUES(1,?)',(revision,));db.execute('INSERT INTO limits VALUES(1,?)',(cap,));db.executemany('INSERT INTO jobs VALUES(?,?,?,0)',jobs);db.commit()
    if readonly:db.execute('PRAGMA query_only=ON')
    return db

def state_of(db):
    return (db.total_changes,db.in_transaction,db.execute('PRAGMA query_only').fetchone()[0],db.execute('SELECT type,name,sql FROM sqlite_schema ORDER BY name').fetchall(),*[db.execute(f'SELECT * FROM {name} ORDER BY 1').fetchall() for name in ('epoch','limits','jobs','unrelated')])

def inputs(readonly):return [(name,fixture(cap,jobs,readonly=readonly))for name,cap,jobs in CASES]
def close_all(cs):
    for _,db in cs:db.close()
def fails(fn,needle=None):
    try:fn()
    except (ValueError,RuntimeError)as e:
        assert needle is None or needle in str(e),(needle,str(e));return
    assert False,'expected refusal'
def oracle(cap,jobs,label):
    remaining=list(jobs);picked=[];left=cap
    if label!='current':
        for _ in range(3 if label=='aggressive' else 2):
            best=None
            for i,j in enumerate(remaining):
                if label=='balanced' and j[1]>left:continue
                rank=(j[1],j[0])if label=='cheap'else(-j[2],j[0])
                if best is None or rank<best[0]:best=(rank,i)
            if best is None:break
            job=remaining.pop(best[1]);picked.append(job);left-=job[1]
    chosen={j[0]for j in picked};overtime=max(0,-left);served=sum(j[2]for j in picked)
    app_gate=not any(j[2]>=10 for j in jobs)or any(j[2]>=10 for j in picked)
    scores=dict(ok=app_gate and not overtime,served=served,overtime=overtime)
    patch=[['jobs',j[0],[*j,0],[*j,1]]for j in sorted(jobs)if j[0]in chosen]
    return scores,patch,chosen

def manual(app,files,cs):
    out=[]
    for name,db in cs:
        s=Session(db,app,create=True)
        try:
            r=s.compare(files,pairs=False,routes=copy.deepcopy(ROUTES))
            out.append(dict(id=name,pin=r['pin'],quotes=r['quotes'],evidence=s.evidence(r['id']),winner=r['winner']))
        finally:s.close()
    return dict(cases=out,rows=manual_matrix(out))
def manual_matrix(cs):
    rows=[]
    for i,q in enumerate(cs[0]['quotes']):
        entries=[];better=equal=worse=feasible=changed=eligible=0
        for c in cs:
            v=c['quotes'][i];b=c['quotes'][0]['served'];x=v['served'];relation='better'if x>b else'worse'if x<b else'equal'
            better+=int(x>b);worse+=int(x<b);equal+=int(x==b);feasible+=int(v['ok']);changed+=int(bool(v['changed']));eligible+=int(v['ok_for_adoption'])
            entries.append(dict(id=c['id'],value=x,baseline=b,relation=relation,feasible=v['ok'],changed=bool(v['changed']),changedRows=v['changed'],eligible=v['ok_for_adoption'],constraintViolations=['overtime']if v['overtime']>0 else[]))
        uniform=feasible==len(entries);rows.append(dict(index=i,strategy=q['strategy'],cases=entries,better=better,equal=equal,worse=worse,feasible=feasible,changed=changed,eligible=eligible,uniformlyFeasible=uniform,improvesWithoutRegression=i>0 and uniform and better>0 and worse==0))
    return rows
def suite(app,files,cs):return compare_scenarios(app,files,cs,pairs=False,routes=ROUTES)
def equal_manual(actual,old):
    assert actual['rows']==old['rows']
    for a,b in zip(actual['cases'],old['cases'],strict=True):
        assert a['id']==b['id']and a['pin']==b['pin']and a['quotes']==b['quotes']and a['evidence']==b['evidence']

with tempfile.TemporaryDirectory(prefix='janus-sql-scenarios-')as td:
    root=pathlib.Path(td);app=root/'repair.py';app.write_text(APP)
    files=[];texts={}
    for name in ('aggressive','balanced','cheap'):
        file=root/(name+'.py');text=policy(name);file.write_text(text);files.append(file);texts[name]=text
    source=inputs(True);oldcs=inputs(False)
    try:
        before=[state_of(db)for _,db in source];r=suite(app,files,source);m=manual(app,files,oldcs);equal_manual(r,m)
        assert [state_of(db)for _,db in source]==before
        assert r['schema']=='compose.sqlite.scenarios/1'and 'winner'not in r and all('owner'not in c and'review'not in c for c in r['cases'])
        assert m['cases'][0]['winner']==1
        assert r['rows'][1]['feasible']==1 and not r['rows'][1]['improvesWithoutRegression']
        assert r['rows'][2]['feasible']==4 and r['rows'][2]['better']==4 and r['rows'][2]['improvesWithoutRegression']
        assert r['rows'][3]['feasible']==2 and r['rows'][3]['cases'][2]['constraintViolations']==[] and not r['rows'][3]['cases'][2]['feasible']
        for case,(_,cap,jobs)in zip(r['cases'],CASES,strict=True):
            b=case['evidence'];assert scenario_plan_pin(b)==r['planPin']
            for v in b['variants']:
                label='+'.join(v['path'])or'current';score,patch,chosen=oracle(cap,jobs,label);assert v['scores']==score and v['patch']==patch,(case['id'],label,v,score,patch)
                after=copy.deepcopy(b['base']);after['jobs']['rows']=[[*j,int(j[0]in chosen)]for j in sorted(jobs)];assert v['after']==model.digest(after)
        assert suite(app,files,source)==r
        mutable_routes=copy.deepcopy(ROUTES);changed=[False]
        def trace(sql):
            if sql=='BEGIN'and not changed[0]:
                changed[0]=True;(root/'balanced.py').write_text('def run(db,app):pass\n');mutable_routes[0][0]='cheap'
        source[1][1].set_trace_callback(trace)
        try:frozen=compare_scenarios(app,files,source,pairs=False,routes=mutable_routes)
        finally:source[1][1].set_trace_callback(None)
        assert changed[0] and frozen==r
        revised=suite(app,files,source);assert revised['planPin']!=r['planPin']and revised['rows'][2]['changed']==0
        (root/'balanced.py').write_text(texts['balanced'])
        fails(lambda:suite(app,files,[]));fails(lambda:suite(app,files,[source[0],source[0]]));fails(lambda:suite(app,files,[(str(i),source[0][1])for i in range(17)]))
        c=fixture(10,CASES[0][2])
        try:fails(lambda:suite(app,files,[('bad',c)]),'query_only')
        finally:c.close()
        c=source[0][1];c.execute('BEGIN')
        try:fails(lambda:suite(app,files,source),'idle SQLite')
        finally:c.rollback()
        c=fixture(10,CASES[0][2],readonly=True,revision=1.5)
        try:fails(lambda:suite(app,files,[('bad',c)]),'revision')
        finally:c.close()
        c=fixture(10,CASES[0][2]);c.execute('ALTER TABLE jobs ADD COLUMN extra INTEGER');c.commit();c.execute('PRAGMA query_only=ON')
        try:fails(lambda:suite(app,files,[source[0],('different',c)]),'schema differs')
        finally:c.close()
        c=fixture(10,CASES[0][2]);c.execute('ALTER TABLE limits ADD COLUMN memo TEXT');c.execute('UPDATE limits SET memo=?',( 'x'*(8*1024*1024),));c.commit();c.execute('PRAGMA query_only=ON')
        try:fails(lambda:suite(app,files,[('large',c)]),'state budget')
        finally:c.close()
        (root/'balanced.py').write_text('def run(db,app):\n if db.execute("SELECT capacity FROM limits").fetchone()[0]==35:raise RuntimeError("scenario failure")\n')
        fails(lambda:suite(app,files,source),'scenario failure');(root/'balanced.py').write_text(texts['balanced'])
        assert [state_of(db)for _,db in source]==before
    finally:close_all(source);close_all(oldcs)
    path=root/'live.sqlite';db=fixture(CASES[0][1],CASES[0][2],path=path);live=Session(db,app,create=True);owner=live.owner
    try:
        with db:
            db.execute('UPDATE limits SET capacity=35 WHERE id=1');db.execute('INSERT INTO jobs VALUES(5,15,9,0)');db.execute('UPDATE epoch SET revision=revision+1 WHERE id=1')
        before=live.state();fails(lambda:live.approve(r['cases'][0]['pin'],2,'suite-not-owner'));assert live.state()==before
        (root/'balanced.py').write_text('def run(db,app):pass\n');other=live.compare(files,pairs=False,routes=copy.deepcopy(ROUTES));assert scenario_plan_pin(live.evidence(other['id']))!=r['planPin'];(root/'balanced.py').write_text(texts['balanced'])
        fresh=live.compare(files,pairs=False,routes=copy.deepcopy(ROUTES));evidence=live.evidence(fresh['id'],rerun=True);assert scenario_plan_pin(evidence)==r['planPin'];assert fresh['revision']==before['revision']==1 and live.state()==before
        expected=oracle(35,[*CASES[0][2],(5,15,9)],'balanced');assert evidence['variants'][2]['patch']==expected[1]and fresh['quotes'][2]['ok_for_adoption']
        adopted=live.approve(fresh['id'],2,'scenario-adopt');assert adopted['state']['revision']==2 and adopted['state']['state']==evidence['variants'][2]['after'];assert {row[0]for row in db.execute('SELECT id FROM jobs WHERE assigned=1')}==expected[2]
        live.close();db.close();db=sqlite3.connect(path);live=Session(db,app,owner=owner);assert live.recover(fresh['id'],'adopt','scenario-adopt')==adopted
        undo=live.undo(fresh['id'],'scenario-undo','scenario-adopt');assert undo['parent']==adopted['id']and live.recover(fresh['id'],'undo','scenario-undo')==undo;assert live.state()==dict(before,revision=3);assert db.execute('SELECT COUNT(*) FROM jobs WHERE assigned=1').fetchone()==(0,);assert db.execute('SELECT capacity FROM limits WHERE id=1').fetchone()==(35,);assert db.execute('SELECT v FROM unrelated').fetchone()==('keep',)
    finally:live.close();db.close()
    times={'manual':[],'suite':[]}
    for i in range(5):
        for name in (('manual','suite')if i%2==0 else('suite','manual')):
            cs=inputs(name=='suite')
            try:
                t=time.perf_counter();value=manual(app,files,cs)if name=='manual'else suite(app,files,cs);times[name].append((time.perf_counter()-t)*1000)
                if name=='manual':equal_manual(r,value)
                else:assert value==r
            finally:close_all(cs)
    print(json.dumps(dict(cases=len(CASES),routes=len(r['rows']),aggressiveFeasible=r['rows'][1]['feasible'],balancedFeasible=r['rows'][2]['feasible'],cheapFeasible=r['rows'][3]['feasible'],manualPublicCalls=len(CASES)*4,suitePublicCalls=1,manualOrchestrationLines=len(__import__('inspect').getsourcelines(manual)[0])+len(__import__('inspect').getsourcelines(manual_matrix)[0]),suiteOrchestrationLines=len(__import__('inspect').getsourcelines(suite)[0]),mediansMs={k:round(statistics.median(v),3)for k,v in times.items()},checks='exact normal Session evidence, independent business oracle, query_only source untouched/no metadata, one source snapshot, fresh live source pin/adopt/recover/undo/unrelated row')))

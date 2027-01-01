#!/usr/bin/env python3
import importlib,json,os,pathlib,shutil,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parents[1];pkg=os.environ.get('JANUS_PYTHON_PACKAGE')
if pkg:
    janus=importlib.import_module(pkg+'.janus');intent_api=importlib.import_module(pkg+'.janus_intents')
else:
    sys.path.insert(0,str(R/'sdk'));janus=importlib.import_module('janus');intent_api=importlib.import_module('janus_intents')
Journal=intent_api.DecisionJournal;PY=str(pathlib.Path(sys.executable).absolute());NODE=str(pathlib.Path(shutil.which('node')).resolve())
SEED={'revision':0,'stock':12,'shipped':0}
CHOICES=[{'units':3},{'units':7},{'units':13}]
def refuses(fn,needle=None):
    try:fn()
    except (ValueError,sqlite3.IntegrityError)as e:
        assert needle is None or needle in str(e),(needle,str(e));return
    raise AssertionError('expected refusal')

def register(folder,kind):
    folder.mkdir();project=folder/'project';spec=R/'examples/native-warehouse'/('spec-json.json'if kind=='json'else'spec-sqlite.json')
    if kind=='json':seed=folder/'seed.json';seed.write_text(json.dumps(dict(SEED,unrelated='keep')))
    else:
        seed=folder/'seed.db'
        with sqlite3.connect(seed)as db:db.executescript('CREATE TABLE inventory(revision INTEGER NOT NULL,stock INTEGER NOT NULL,shipped INTEGER NOT NULL);INSERT INTO inventory VALUES(0,12,0);CREATE TABLE prior(stock INTEGER NOT NULL,shipped INTEGER NOT NULL);CREATE TABLE unrelated(v TEXT NOT NULL);INSERT INTO unrelated VALUES("keep");')
    owner=janus.register(project,spec,seed)['owner'];target=folder/'target.json';target.write_text(json.dumps({'schema':'janus.target/1','owner':owner,'project':str(project)}));return target,project,owner

def stored(project,kind,revision,stock,shipped):
    if kind=='json':
        expected={'revision':revision,'stock':stock,'shipped':shipped,'unrelated':'keep'}
        if stock==9:expected['prior']={'stock':12,'shipped':0}
        actual=json.loads((project/'app.json').read_text())['data'];assert actual==expected,(actual,expected)
    else:
        with sqlite3.connect(project/'app.db')as db:assert db.execute('SELECT * FROM inventory').fetchone()==(revision,stock,shipped)and db.execute('SELECT v FROM unrelated').fetchone()==('keep',)

def open_journal(path,create=False):
    db=sqlite3.connect(path,timeout=10);db.execute('PRAGMA synchronous=FULL')
    if create:db.execute('CREATE TABLE ui_notes(v TEXT NOT NULL)');db.execute('INSERT INTO ui_notes VALUES("keep")');db.commit()
    return db,Journal(db,create=create)

with tempfile.TemporaryDirectory(prefix='janus-cross-intents-') as td:
    w=pathlib.Path(td)
    pyworker=w/'pyworker.py'
    pyworker.write_text(f"""import sys,sqlite3,json,os,importlib
pkg=os.environ.get('JANUS_PYTHON_PACKAGE')
if pkg:
 DecisionJournal=importlib.import_module(pkg+'.janus_intents').DecisionJournal
else:
 sys.path.insert(0,{str(R/'sdk')!r})
 from janus_intents import DecisionJournal
db=sqlite3.connect(sys.argv[1],timeout=10);db.execute('PRAGMA synchronous=FULL')
try:print(json.dumps(DecisionJournal(db).dispatch(sys.argv[2],node={NODE!r})))
except Exception as e:print(e,file=sys.stderr);sys.exit(2)
finally:db.close()
""")
    def jcmd(path,mode,*args):return [NODE,os.environ.get('JANUS_INTENTS_NODE_WORKER',str(R/'qa/decision-intents-node.mjs')),str(path),mode,*map(str,args)]
    def run(path,mode,*args,expected=0,needle=None):
        r=subprocess.run(jcmd(path,mode,*args),capture_output=True,text=True,timeout=25)
        assert r.returncode==expected,(r.returncode,r.stdout,r.stderr)
        if needle:assert needle in r.stderr,r.stderr
        return json.loads(r.stdout) if r.stdout.strip() and expected==0 else r
    for kind in ('json','sqlite'):
        target,project,owner=register(w/(kind+'-original'),kind);replacement,other,other_owner=register(w/(kind+'-replacement'),kind)
        orig=json.loads(target.read_text());assert orig['owner']!=other_owner
        with janus.client(orig,node=NODE)as c:review=c.review(CHOICES,'fulfill','max');assert review['winner']==1
        path=w/(kind+'-journal.db');db,j=open_journal(path,True)
        intent=j.record_adoption(target,review['id'],0);db.close();target.write_text(replacement.read_text())
        assert run(path,'get',intent['id'])==intent
        for mode in ('temp-before','temp-after','main-after'):
            run(path,mode,intent['id'],expected=2,needle='must have no triggers')
            db=sqlite3.connect(path)
            db.execute('DROP TRIGGER IF EXISTS bad_claim');db.commit();db.close()
            assert run(path,'get',intent['id'])==intent
            stored(project,kind,0,12,0)
        for before in (True,False):
            db=sqlite3.connect(path);db.execute('PRAGMA synchronous=FULL')
            sql="CREATE TEMP TRIGGER bad_claim AFTER UPDATE OF phase ON main.janus_client_intents WHEN NEW.phase='uncertain' BEGIN UPDATE janus_client_intents SET request_key='different-application-key' WHERE id=NEW.id; END"
            if before:
                db.execute(sql);refuses(lambda:Journal(db),'must have no triggers')
            else:
                j=Journal(db);db.execute(sql);refuses(lambda:j.dispatch(intent['id'],node=NODE),'must have no triggers')
            db.close();assert run(path,'get',intent['id'])==intent;stored(project,kind,0,12,0)
        db,j=open_journal(path);db.execute("CREATE TRIGGER bad_claim AFTER UPDATE OF phase ON main.janus_client_intents WHEN NEW.phase='uncertain' BEGIN UPDATE janus_client_intents SET request_key='different-application-key' WHERE id=NEW.id; END")
        refuses(lambda:j.dispatch(intent['id'],node=NODE),'must have no triggers')
        db.execute('DROP TRIGGER bad_claim');db.commit();db.close();assert run(path,'get',intent['id'])==intent;stored(project,kind,0,12,0)
        run(path,'reconcile',intent['id'],expected=2,needle='not dispatched')
        run(path,'crash',intent['id'],expected=91)
        stored(project,kind,1,9,3);stored(other,kind,0,12,0)
        db,j=open_journal(path);assert j.get(intent['id'])['phase']=='uncertain';db.close()
        run(path,'dispatch',intent['id'],expected=2,needle='never redispatch')
        db,j=open_journal(path);recovered=j.reconcile(intent['id'],node=NODE);db.close();assert recovered['phase']=='confirmed'
        with janus.client(orig,node=NODE)as c:assert c.recover(review['id'],'adopt',intent['key'])==recovered['receipt']
        moved=project.with_name('unavailable');project.rename(moved)
        try:assert run(path,'get',intent['id'])==recovered;assert run(path,'reconcile',intent['id'])==recovered
        finally:moved.rename(project)
        reversal=run(path,'recordUndo',intent['id']);assert reversal['parent_key']==intent['key'] and reversal['parent_receipt']==recovered['receipt']['id']
        stored(project,kind,1,9,3)
        db,j=open_journal(path);undone=j.dispatch(reversal['id'],node=NODE);assert undone['receipt']['parent']==recovered['receipt']['id'];assert db.execute('SELECT v FROM ui_notes').fetchone()==('keep',);db.close()
        assert run(path,'get',reversal['id'])==undone;stored(project,kind,2,12,0);stored(other,kind,0,12,0)
        with janus.client(orig,node=NODE)as c:second=c.review(CHOICES,'fulfill','max')
        # Node-created journal must be byte-compatible with Python's schema and records.
        path2=w/(kind+'-node-journal.db');assert run(path2,'create')==[]
        bad=run(path2,'record',json.dumps(orig),second['id'],-1,expected=2,needle='invalid selected index')
        ni=run(path2,'record',json.dumps(orig),second['id'],0);db,j=open_journal(path2);assert j.get(ni['id'])==ni
        # Independently launched two language workers race on one explicit staged record.
        a=subprocess.Popen(jcmd(path2,'dispatch',ni['id']),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        b=subprocess.Popen([PY,'-B',str(pyworker),str(path2),ni['id']],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            ao,ae=a.communicate(timeout=25);bo,be=b.communicate(timeout=25)
        finally:
            for proc in (a,b):
                if proc.poll()is None:proc.kill();proc.wait(timeout=5)
        assert sorted([a.returncode,b.returncode])==[0,2],(ao,ae,bo,be)
        assert 'never redispatch' in (ae if a.returncode else be),(ae,be)
        receipt=json.loads(ao if a.returncode==0 else bo);assert receipt['phase']=='confirmed' and j.get(ni['id'])==receipt
        stored(project,kind,3,9,3)
        assert run(path2,'reconcile',ni['id'])==receipt
        final=j.record_undo(ni['id']);db.close()
        nodeundo=run(path2,'dispatch',final['id']);assert nodeundo['phase']=='confirmed' and nodeundo['receipt']['parent']==receipt['receipt']['id']
        stored(project,kind,4,12,0);stored(other,kind,0,12,0)
        print(kind,'Python→Node post-commit crash→Python recovery; Node/Python actual concurrent claim; offline receipt; bidirectional undo; replacement and unrelated state unchanged',flush=True)
    print('CROSS-LANGUAGE QUEUE PASS',flush=True)

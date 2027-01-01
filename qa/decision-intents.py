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

with tempfile.TemporaryDirectory(prefix='janus-decision-intents-')as td:
    w=pathlib.Path(td);worker=w/'worker.py'
    worker.write_text(f'''import importlib,json,os,sqlite3,sys,pathlib
pkg=os.environ.get('JANUS_PYTHON_PACKAGE')
if pkg:api=importlib.import_module(pkg+'.janus_intents')
else:
 sys.path.insert(0,{str(R/'sdk')!r});api=importlib.import_module('janus_intents')
path,ident,mode,log,node=sys.argv[1:];original=api.client
class Instrumented:
 def __init__(self,inner):self.inner=inner
 def __enter__(self):self.inner.__enter__();return self
 def __exit__(self,*args):return self.inner.__exit__(*args)
 def __getattr__(self,k):return getattr(self.inner,k)
 def approve_keyed(self,*args):
  with open(log,'a')as f:f.write(json.dumps(['adopt',*args])+'\\n')
  result=self.inner.approve_keyed(*args)
  if mode=='crash':self.inner.close();os._exit(91)
  return result
 def undo_keyed(self,*args):
  with open(log,'a')as f:f.write(json.dumps(['undo',*args])+'\\n')
  return self.inner.undo_keyed(*args)
def instrumented(*args,**kwargs):return Instrumented(original(*args,**kwargs))
api.client=instrumented
db=sqlite3.connect(path,timeout=10);db.execute('PRAGMA synchronous=FULL')
try:print(json.dumps(api.DecisionJournal(db).dispatch(ident,node=node),separators=(',',':')))
except Exception as e:print(str(e),file=sys.stderr);sys.exit(2)
finally:db.close()
''')
    def cmd(path,id,mode,log):return [PY,'-B',str(worker),str(path),id,mode,str(log),NODE]
    def run(path,id,mode,log,expected=0):
        r=subprocess.run(cmd(path,id,mode,log),capture_output=True,text=True,timeout=20);assert r.returncode==expected,(r.returncode,r.stdout,r.stderr);return r
    for kind in ('json','sqlite'):
        target,project,owner=register(w/(kind+'-original'),kind);replacement,other_project,other_owner=register(w/(kind+'-replacement'),kind)
        original=json.loads(target.read_text());assert owner!=other_owner
        with janus.client(original,node=NODE)as c:review=c.review(CHOICES,'fulfill','max');assert review['winner']==1 and c.state()==SEED
        path=w/(kind+'-journal.db');log=w/(kind+'-dispatches');db,j=open_journal(path,True)
        intent=j.record_adoption(target,review['id'],0);assert intent['phase']=='staged'and intent['owner']==owner and intent['target']==original and intent['index']==0 and intent['receipt']is None
        stored(project,kind,0,12,0);refuses(lambda:j.reconcile(intent['id'],node=NODE),'not dispatched');refuses(lambda:j.record_adoption(target,review['id'],1));db.close()
        target.write_text(replacement.read_text())
        crashed=run(path,intent['id'],'crash',log,91);assert not crashed.stdout
        stored(project,kind,1,9,3);stored(other_project,kind,0,12,0)
        db,j=open_journal(path)
        row=j.get(intent['id']);assert row['phase']=='uncertain'and row['receipt']is None and row['key']==intent['key'];assert len(j.list())==1
        refuses(lambda:j.dispatch(intent['id'],node=NODE),'never redispatch')
        assert [json.loads(x)for x in log.read_text().splitlines()]==[['adopt',review['id'],0,intent['key']]]
        recovered=j.reconcile(intent['id'],node=NODE);assert recovered['phase']=='confirmed'and recovered['receipt']
        with janus.client(original,node=NODE)as c:
            assert c.owner==owner and c.recover(review['id'],'adopt',intent['key'])==recovered['receipt']and c.state()=={'revision':1,'stock':9,'shipped':3}
        moved=project.with_name('temporarily-unavailable');project.rename(moved)
        try:assert j.get(intent['id'])==recovered and j.reconcile(intent['id'],node=NODE)==recovered
        finally:moved.rename(project)
        reversal=j.record_undo(intent['id']);assert reversal['phase']=='staged'and reversal['key']!=intent['key']and reversal['parent_key']==intent['key']and reversal['parent_receipt']==recovered['receipt']['id'];stored(project,kind,1,9,3);db.close()
        undone=json.loads(run(path,reversal['id'],'normal',log).stdout);assert undone['phase']=='confirmed'and undone['receipt']['parent']==recovered['receipt']['id']
        db,j=open_journal(path);assert j.get(reversal['id'])==undone and len(j.list())==2;assert db.execute('SELECT v FROM ui_notes').fetchone()==('keep',)
        with janus.client(original,node=NODE)as c:assert c.recover(review['id'],'undo',reversal['key'])==undone['receipt']
        stored(project,kind,2,12,0);stored(other_project,kind,0,12,0)
        assert [json.loads(x)[0]for x in log.read_text().splitlines()]==['adopt','undo']
        print(kind,'actual UI→worker commit/crash→original-key recovery→separate undo; receipt durable offline; replacement untouched',flush=True)
        if kind=='sqlite':
            with janus.client(original,node=NODE)as c:second=c.review(CHOICES,'fulfill','max')
            next_intent=j.record_adoption(original,second['id'],0);db.close();old_count=len(log.read_text().splitlines())
            a=subprocess.Popen(cmd(path,next_intent['id'],'normal',log),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            b=subprocess.Popen(cmd(path,next_intent['id'],'normal',log),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                outa,erra=a.communicate(timeout=20);outb,errb=b.communicate(timeout=20)
            finally:
                for proc in (a,b):
                    if proc.poll()is None:proc.terminate();proc.wait(timeout=5)
            assert sorted([a.returncode,b.returncode])==[0,2],(a.returncode,b.returncode,erra,errb);assert 'never redispatch' in (erra if a.returncode else errb)
            assert [json.loads(x)for x in log.read_text().splitlines()[old_count:]]==[['adopt',second['id'],0,next_intent['key']]]
            db,j=open_journal(path);assert j.get(next_intent['id'])['phase']=='confirmed';stored(project,kind,3,9,3)
            final=j.record_undo(next_intent['id']);j.dispatch(final['id'],node=NODE);stored(project,kind,4,12,0)
            print('two real executor processes, one claim/provider mutation; explicit cleanup reversal',flush=True)
        db.close()
    with sqlite3.connect(':memory:')as mem:refuses(lambda:Journal(mem,create=True),'file-backed')
    print('explicit staged/uncertain/confirmed UI queue, no automatic resend; exact durable provider receipts')

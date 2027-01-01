"""Node async Compose and native Python decision client share normalized SQL."""
import copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
from compose_document_client import ComposeDocumentClient,digest
from janus_document import DocumentProvider

JOBS=[('A',35,8,'east'),('B',20,4,'west'),('C',50,10,'east'),('D',15,3,'north'),
      ('E',25,7,'west'),('F',40,5,'north'),('G',10,2,'east'),('H',30,6,'north')]
TECH='café 😀\u2028line\n\\tab\t'
def db_open(file):return sqlite3.connect(file,isolation_level=None,timeout=5)
def init(file):
 with db_open(file)as db:
  db.executescript("PRAGMA journal_mode=WAL;CREATE TABLE companies(id TEXT PRIMARY KEY,revision INTEGER NOT NULL,technician TEXT NOT NULL);CREATE TABLE jobs(company TEXT NOT NULL,id TEXT NOT NULL,position INTEGER NOT NULL,minutes INTEGER NOT NULL CHECK(minutes>0),priority INTEGER NOT NULL,zone TEXT NOT NULL,schedule INTEGER,PRIMARY KEY(company,id));CREATE TABLE decision_journal(company TEXT PRIMARY KEY,body TEXT NOT NULL);CREATE TABLE audit(v TEXT NOT NULL);INSERT INTO audit VALUES('untouched');INSERT INTO companies VALUES('other',0,'other tenant');INSERT INTO jobs VALUES('other','Z',0,10,1,'north',NULL)")
  db.execute("INSERT INTO companies VALUES('repair',0,?)",(TECH,))
  db.executemany("INSERT INTO jobs VALUES('repair',?,?,?,?,?,NULL)",[(id,i,minutes,priority,zone)for i,(id,minutes,priority,zone)in enumerate(JOBS)])
class RepairStore:
 def __init__(self,db):
  self.db=db;self.calls=0;self.hook=None;self.lost=None;self.fail_read=False;self.fail_after_commit=False
 def _read(self):
  rev,tech=self.db.execute("SELECT revision,technician FROM companies WHERE id='repair'").fetchone()
  rows=self.db.execute("SELECT id,minutes,priority,zone,schedule FROM jobs WHERE company='repair' ORDER BY position").fetchall()
  def job(r):return dict(zip(('id','minutes','priority','zone'),r[:4]))
  state=dict(revision=rev,work=dict(remaining=[job(r)for r in rows if r[4]is None],scheduled=[job(r)for r in sorted((r for r in rows if r[4]is not None),key=lambda r:r[4])]),technician=tech)
  meta=self.db.execute("SELECT body FROM decision_journal WHERE company='repair'").fetchone()
  return dict(state=state,**(dict(meta=json.loads(meta[0]))if meta else {}))
 def read(self):
  if self.fail_read:self.fail_read=False;raise OSError('injected next read failed')
  assert not self.db.in_transaction
  self.db.execute('BEGIN')
  try:
   value=self._read();self.db.execute('COMMIT');return value
  except BaseException:
   if self.db.in_transaction:self.db.execute('ROLLBACK')
   raise
 def commit(self,prior,next):
  self.calls+=1
  if self.hook:
   hook=self.hook;self.hook=None;hook()
  assert not self.db.in_transaction
  self.db.execute('BEGIN IMMEDIATE')
  try:
   now=self._read()
   if now!=prior:self.db.execute('ROLLBACK');return False
   state=next['state'];old=now['state']
   if state['revision']!=old['revision']:
    assert state['revision']==old['revision']+1
    remaining=state['work']['remaining'];scheduled=state['work']['scheduled'];jobs=remaining+scheduled
    assert len(jobs)==len(old['work']['remaining'])+len(old['work']['scheduled']) and len({j['id']for j in jobs})==len(jobs)
    for i,j in enumerate(jobs):
     schedule=None if i<len(remaining)else i-len(remaining)
     assert self.db.execute("UPDATE OR ABORT jobs SET schedule=? WHERE company='repair' AND id=? AND minutes=? AND priority=? AND zone=?",(schedule,j['id'],j['minutes'],j['priority'],j['zone'])).rowcount==1
    assert self.db.execute("UPDATE OR ABORT companies SET revision=?,technician=? WHERE id='repair'",(state['revision'],state['technician'])).rowcount==1
   else:assert state==old
   self.db.execute("INSERT INTO decision_journal VALUES('repair',?) ON CONFLICT(company) DO UPDATE SET body=excluded.body",(json.dumps(next['meta'],ensure_ascii=False,separators=(',',':')),))
   assert self._read()==next
   self.db.execute('COMMIT')
   if self.lost=='exit':os._exit(17)
   if self.lost=='raise':self.lost=None;raise OSError('committed, reply lost')
   if self.fail_after_commit:self.fail_after_commit=False;self.fail_read=True
   return True
  except BaseException:
   if self.db.in_transaction:self.db.execute('ROLLBACK')
   raise
def node(file,op,owner,*args,exit=0):
 p=subprocess.run(['node',str(ROOT/'qa/compose-cross-node.mjs'),str(file),op,owner,*[json.dumps(x,ensure_ascii=True)for x in args]],capture_output=True,text=True,timeout=20)
 assert p.returncode==exit,(op,p.returncode,p.stdout,p.stderr)
 if exit:assert not p.stdout;return None
 return json.loads(p.stdout)
def reject(fn,match,cls=ValueError):
 try:fn()
 except cls as e:assert match in str(e),(match,e)
 else:raise AssertionError('expected '+match)
def ordinary(db,advance=True):
 db.execute("UPDATE companies SET technician=?,revision=revision+? WHERE id='repair'",('ordinary writer',int(advance)))
def main():
 with tempfile.TemporaryDirectory()as tmp:
  d=pathlib.Path(tmp);file=d/'app.db';init(file);plan=d/'plan';plan.mkdir()
  owner=node(file,'init','')['owner']
  db=db_open(file);other=db_open(file)
  store=RepairStore(db)
  untouched=other.execute("SELECT * FROM jobs WHERE company='other'").fetchall(),other.execute("SELECT * FROM companies WHERE id='other'").fetchall(),other.execute("SELECT * FROM audit").fetchall()
  try:
   reject(lambda:ComposeDocumentClient(store,owner='wrong'),'different owner')
   with ComposeDocumentClient(store,owner=owner)as p:
    base=p.state();assert base['technician']==TECH
    canonical_value={'10':'ten','2':'two','a':[True,None,-9007199254740991,'café 😀\u2028\n\\\t']}
    assert digest(canonical_value)==node(file,'digest',owner,canonical_value)
    reject(lambda:digest({'':1}),'printable ASCII keys')
    node(file,'digest',owner,{'':1},exit=1)
    r=node(file,'compare',owner,str(plan));b=p.evidence(r['id'])
    assert digest(b)==r['pin']
    assert [v['draft']['scheduled'] for v in b['variants'][1:]]==[
     [dict(id='C',minutes=50,priority=10,zone='east'),dict(id='G',minutes=10,priority=2,zone='east')],
     [dict(id='G',minutes=10,priority=2,zone='east'),dict(id='C',minutes=50,priority=10,zone='east')]]
    assert [v['metrics']for v in b['variants'][1:]]==[dict(minutes=60,weighted=12,remaining=6)]*2
    # Native review plan hash covers quotes, not the stored winner. A false
    # winner with equal scores must not be reported by Python inspection/history.
    original_meta=other.execute("SELECT body FROM decision_journal WHERE company='repair'").fetchone()[0]
    damaged=json.loads(original_meta);damaged['reviews'][0]['winner']=2
    other.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(json.dumps(damaged),))
    try:
     reject(lambda:p.inspect(r['id']),'invalid evidence winner')
     reject(p.history,'invalid evidence winner')
    finally:other.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(original_meta,))
    assert p.inspect(r['id'])['winner']==1
    # Python approval is saved material, with no JS process in the API.
    a=p.approve(r['id'],1,'python-adopt')
    assert a['state']=={**base,'revision':1,'work':b['variants'][1]['draft']}
    # Receipt fields are outside the native plan hash; Python must not report
    # an internally inconsistent stored receipt as confirmed.
    original_meta=other.execute("SELECT body FROM decision_journal WHERE company='repair'").fetchone()[0]
    def damage_receipt(meta,field,value):meta['reviews'][0]['adopt'][field]=value
    for field,value in [('state',{**a['state'],'technician':'wrong receipt state'}),
                        ('input',{'pin':'wrong','index':1}),('quote',{**a['quote'],'weighted':999}),
                        ('key','wrong'),('base',2),('parent','wrong')]:
     damaged=json.loads(original_meta);damage_receipt(damaged,field,value)
     other.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(json.dumps(damaged),))
     try:
      reject(lambda:p.recover(r['id'],'adopt','python-adopt'),'invalid approval receipt')
      reject(p.history,'invalid approval receipt')
     finally:other.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(original_meta,))
    assert p.recover(r['id'],'adopt','python-adopt')==a
    assert node(file,'recover',owner,r['id'],'adopt','python-adopt')==a
    assert node(file,'replay',owner,r['id'])['matches']is True
    assert p.approve(r['id'],1,'python-adopt')==a
    reject(lambda:p.approve(r['id'],1,'wrong-key'),'already decided')
    reject(lambda:p.approve(r['id'],2,'python-adopt'),'different selection')
    u=node(file,'undo',owner,r['id'],'node-undo','python-adopt')
    assert p.recover(r['id'],'undo','node-undo')==u and u['state']=={**base,'revision':2}
    original_meta=other.execute("SELECT body FROM decision_journal WHERE company='repair'").fetchone()[0]
    for field,value in [('state',{**u['state'],'technician':'wrong reverse state'}),('parent','not-the-adopt-id'),('base',99),('quote',{}),('input',{})]:
     damaged=json.loads(original_meta);damaged['reviews'][0]['undo'][field]=value
     other.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(json.dumps(damaged),))
     try:reject(lambda:p.recover(r['id'],'undo','node-undo'),'invalid reversal receipt')
     finally:other.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(original_meta,))
    assert p.recover(r['id'],'undo','node-undo')==u
    r=node(file,'compare',owner,str(plan));a=node(file,'approve',owner,r['id'],2,'node-adopt')
    u=p.undo(r['id'],'python-undo','node-adopt')
    assert u['parent']==a['id'] and node(file,'recover',owner,r['id'],'undo','python-undo')==u
    assert u['state']=={**base,'revision':4}
    # Actual Python process dies after committing; Node independently recovers.
    r=node(file,'compare',owner,str(plan))
    child=subprocess.run([sys.executable,'-BS',__file__,'lost',str(file),owner,r['id']],capture_output=True,text=True,timeout=20)
    assert child.returncode==17 and not child.stdout,(child.returncode,child.stderr)
    a=node(file,'recover',owner,r['id'],'adopt','lost-python')
    assert a==p.recover(r['id'],'adopt','lost-python')and a['state']['revision']==5
    node(file,'undo',owner,r['id'],'node-after-loss','lost-python')
    # Ordinary async Node worker dies after COMMIT, Python recovers.
    r=node(file,'compare',owner,str(plan))
    node(file,'lost-approve',owner,r['id'],1,'lost-node',exit=17)
    a=p.recover(r['id'],'adopt','lost-node');assert a['state']['revision']==7
    u=p.undo(r['id'],'python-after-loss','lost-node')
    assert u['state']=={**base,'revision':8}
    # Normal confirmed CAS returns the receipt without an extra read.
    r=node(file,'compare',owner,str(plan));store.fail_after_commit=True
    a=p.approve(r['id'],1,'confirmed-python')
    reject(lambda:p.recover(r['id'],'adopt','confirmed-python'),'injected next read failed',OSError)
    assert p.recover(r['id'],'adopt','confirmed-python')==a
    p.undo(r['id'],'clear-confirmed','confirmed-python')
    # Unknown commit rejects further writes but leaves historical reads.
    r=node(file,'compare',owner,str(plan));store.lost='raise'
    reject(lambda:p.approve(r['id'],1,'unknown-python'),'outcome uncertain')
    calls=store.calls
    reject(lambda:p.update(lambda s:s.update(revision=s['revision']+1)),'outcome uncertain')
    assert store.calls==calls
    a=p.recover(r['id'],'adopt','unknown-python')
    assert node(file,'recover',owner,r['id'],'adopt','unknown-python')==a
   with ComposeDocumentClient(store,owner=owner)as p:
    p.undo(r['id'],'reopen-reverse','unknown-python')
    # Same revision application edit blocks stale adoption before writing.
    r=node(file,'compare',owner,str(plan));ordinary(other,False);calls=store.calls
    reject(lambda:p.approve(r['id'],1,'stale'),'changed')
    assert store.calls==calls
    # Interleaving between Python read/commit CAS: no journal or draft.
    r=node(file,'compare',owner,str(plan));store.hook=lambda:ordinary(other,True);calls=store.calls
    reject(lambda:p.approve(r['id'],1,'racing'),'document changed')
    assert store.calls==calls+1 and p.inspect(r['id'])['status']=='prepared'
    reject(lambda:p.recover(r['id'],'adopt','racing'),'matching')
    assert p.state()['work']==base['work']
    # Python ordinary guarded application update invalidates Node evidence.
    r=node(file,'compare',owner,str(plan))
    p.update(lambda s:s.update(revision=s['revision']+1,technician='Python edit'))
    node(file,'approve',owner,r['id'],1,'node-stale',exit=1)
    assert node(file,'state',owner)==p.state()
    assert not hasattr(p,'compare') and not hasattr(p,'replay')
   assert untouched==(other.execute("SELECT * FROM jobs WHERE company='other'").fetchall(),other.execute("SELECT * FROM companies WHERE id='other'").fetchall(),other.execute("SELECT * FROM audit").fetchall())
   print('Native Python/Node async Compose same normalized SQLite tenant+journal: exact Unicode pin, independent outcomes, both-language approve/undo/recovery, real lost replies, quarantine, exact receipt, same-revision stale and CAS race, isolated rows PASS')
  finally:db.close();other.close()
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='lost':
  file,owner,id=sys.argv[2:]
  store=RepairStore(db_open(file));store.lost='exit'
  ComposeDocumentClient(store,owner=owner).approve(id,1,'lost-python')
  raise SystemExit(99)
 main()

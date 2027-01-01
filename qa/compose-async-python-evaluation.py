"""Actual on-disk application and clean subprocesses; optional installed wheel."""
import asyncio,time,sqlite3,sys,tempfile,pathlib
if len(sys.argv)>1 and sys.argv[1]=='--installed':
 from swirlcreative_janus_source.janus_compose import Session
else:
 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
 from sdk.janus_compose import Session
APP='''tables=["jobs"]
write=tables
metric="cost"
order="min"
maximum={"over":0}
def score(db):
 rows=db.execute("SELECT minutes,zone,crew FROM jobs").fetchall()
 loads=[sum(m for m,z,c in rows if c==k) for k in range(3)]
 return {"ok":all(0<=c<3 for m,z,c in rows),"over":sum(max(0,x-11) for x in loads),"cost":sum((abs(z-c)*7+c+1)*m if 0<=c<3 else 100*m for m,z,c in rows)}
'''
GREEDY='''def run(db,app):
 rows=db.execute("SELECT id,minutes,zone FROM jobs ORDER BY minutes DESC,id").fetchall()
 loads=[0,0,0]
 for i,m,z in rows:
  c=min((k for k in range(3) if loads[k]+m<=11),key=lambda k:(abs(z-k)*7+k+1,k))
  loads[c]+=m
  db.execute("UPDATE jobs SET crew=? WHERE id=?",(c,i))
'''
OPTIMUM='''from itertools import product
def run(db,app):
 rows=db.execute("SELECT id,minutes,zone FROM jobs ORDER BY id").fetchall()
 costs=[[ (abs(z-k)*7+k+1)*m for k in range(3)] for i,m,z in rows]
 best=None
 for choice in product(range(3),repeat=len(rows)):
  loads=[0,0,0];cost=0
  for j,k in enumerate(choice):
   loads[k]+=rows[j][1]
   if loads[k]>11:break
   cost+=costs[j][k]
  else:
   if best is None or cost<best[0]:best=(cost,choice)
 assert best is not None
 db.executemany("UPDATE jobs SET crew=? WHERE id=?",[(k,rows[j][0])for j,k in enumerate(best[1])])
'''
JOBS=[(i+1,m,z,-1) for i,(m,z) in enumerate([(3,1),(4,1),(3,1),(2,0),(2,1),(1,2),(2,0),(2,2),(4,1),(3,0),(2,1),(2,1)])]
def oracle(rows):
 states={(0,0,0):0}
 for i,m,z,c in rows:
  nxt={}
  for loads,v in states.items():
   for k in range(3):
    dst=list(loads);dst[k]+=m
    if dst[k]>11:continue
    dst=tuple(dst);cost=v+(abs(z-k)*7+k+1)*m
    nxt[dst]=min(nxt.get(dst,10**9),cost)
  states=nxt
 return min(states.values())

async def main(root):
 path=root/'application.db'
 db=sqlite3.connect(path);db.executescript('CREATE TABLE epoch(id INTEGER PRIMARY KEY,revision INTEGER NOT NULL);INSERT INTO epoch VALUES(1,0);CREATE TABLE jobs(id INTEGER PRIMARY KEY,minutes INTEGER,zone INTEGER,crew INTEGER);')
 db.executemany('INSERT INTO jobs VALUES(?,?,?,?)',JOBS);db.commit()
 s=Session(db,root/'app.py',create=True);files=[root/'greedy.py',root/'optimum.py']
 async def measure(fn,asynchronous):
  ticks=[]
  async def heartbeat():
   while True:
    ticks.append(time.perf_counter());await asyncio.sleep(.005)
  task=asyncio.create_task(heartbeat());await asyncio.sleep(0);at=time.perf_counter()
  try:r=await fn() if asynchronous else fn()
  finally:
   elapsed=time.perf_counter()-at
   task.cancel()
   try:await task
   except asyncio.CancelledError:pass
  return r,elapsed,len(ticks)-1
 a,t0,n0=await measure(lambda:s.compare(files,pairs=False),False)
 b,t1,n1=await measure(lambda:s.compare_async(files,pairs=False),True)
 print('sync',round(t0*1000,1),n0,'async',round(t1*1000,1),n1,'costs',[q['cost']for q in b['quotes']])
 assert a['pin']==b['pin'] and a['quotes']==b['quotes'] and b['quotes'][2]['cost']==oracle(JOBS)
 assert n0==0 and n1>5
 rr=await s.compare_async(files,pairs=False,reuse=b['id']);assert rr['pin']==b['pin'] and rr['reused']==['current','greedy','optimum']
 assert b['quotes'][1]['ok_for_adoption']; ad=s.approve(rr['id'],1,'choose-greedy');assert s.recover(rr['id'],'adopt','choose-greedy')==ad
 assert db.execute('SELECT count(*) FROM jobs WHERE crew<0').fetchone()[0]==0
 un=s.undo(rr['id'],'reverse-greedy','choose-greedy');assert s.recover(rr['id'],'undo','reverse-greedy')==un
 assert db.execute('SELECT * FROM jobs ORDER BY id').fetchall()==JOBS
 def counts():return len(s.history()),db.execute('SELECT count(*) FROM trial_evidence').fetchone()[0]
 before=counts()
 task=asyncio.create_task(s.compare_async(files,pairs=False));await asyncio.sleep(.05)
 with sqlite3.connect(path)as independent:
  independent.execute('UPDATE jobs SET zone=0 WHERE id=1');independent.execute('UPDATE epoch SET revision=revision+1 WHERE id=1')
 try:await task;raise AssertionError('stale accepted')
 except ValueError as e:assert 'application changed' in str(e),str(e)
 assert counts()==before
 try:await s.compare_async([root/'hang.py'],pairs=False,timeout_s=.15);raise AssertionError('timeout accepted')
 except TimeoutError:pass
 assert counts()==before
 task=asyncio.create_task(s.compare_async([root/'hang.py'],pairs=False,timeout_s=10));await asyncio.sleep(.1);task.cancel()
 try:await task;raise AssertionError('cancel accepted')
 except asyncio.CancelledError:pass
 assert counts()==before
 try:await s.compare_async([root/'exit.py'],pairs=False);raise AssertionError('exit accepted')
 except ValueError as e:assert 'child failed' in str(e),str(e)
 assert counts()==before
 tasks=[asyncio.create_task(s.compare_async([root/'hang.py'],pairs=False,timeout_s=10))for _ in range(4)]
 await asyncio.sleep(.1)
 try:await s.compare_async([root/'greedy.py'],pairs=False);raise AssertionError('capacity accepted')
 except ValueError as e:assert 'capacity' in str(e),str(e)
 for q in tasks:q.cancel()
 await asyncio.sleep(0)
 for q in tasks:q.cancel()
 results=await asyncio.gather(*tasks,return_exceptions=True);assert all(isinstance(x,asyncio.CancelledError)for x in results)
 assert counts()==before
 import os
 try:os.waitpid(-1,os.WNOHANG);raise AssertionError('child remains')
 except ChildProcessError:pass
 fresh=await s.compare_async([root/'greedy.py'],pairs=False);assert fresh['revision']==3
 print('identical evidence/reuse, independent optimum, explicit nonwinner keyed adoption/undo, stale, timeout, cancel, child exit, readmission PASS')
 s.close();db.close()

if __name__=='__main__':
 with tempfile.TemporaryDirectory(prefix='janus-async-evaluation-')as d:
  root=pathlib.Path(d)
  for name,source in {'app.py':APP,'greedy.py':GREEDY,'optimum.py':OPTIMUM,'hang.py':'def run(db,app):\n while True: pass','exit.py':'import os\ndef run(db,app):os._exit(17)'}.items():
   (root/name).write_text(source)
  asyncio.run(main(root))

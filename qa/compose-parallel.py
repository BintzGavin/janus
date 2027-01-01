"""Independent oracle and real persistent SQLite route comparison in clean processes."""
import importlib.util,json,pathlib,sys,tempfile,time,statistics,sqlite3
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE=pathlib.Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT
spec=importlib.util.spec_from_file_location('routes',ROOT/'qa/compose-routes.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
def main():
 with tempfile.TemporaryDirectory(prefix='janus-parallel-')as tmp:
  root=pathlib.Path(tmp);d=root/'sqlite';db,plan=r.seed(d,'sqlite');file=d/'plan.json';project=d/'project.json'
  import itertools
  routes=[list(x)for depth in range(1,5)for x in itertools.product(('receive','reserve','dispatch'),repeat=depth)][:63]+[['receive','reserve','dispatch']*4]
  plan['routes']=routes;r.write(file,plan)
  r.call(d,'init','sqlite',db,file,project,base=BASE)
  prior=r.call(d,'compare',project,base=BASE)
  assert r.call(d,'replay',project,prior['id'])['pin']==prior['pin']
  assert [q['value']for q in prior['quotes']]==[r.score(r.INITIAL)]+[r.score(r.oracle(x))for x in routes]
  before=db.read_bytes()
  for workers in (1,2,4,8):
   plan['workers']=workers;r.write(file,plan)
   p=r.call(d,'preview','sqlite',db,file)
   assert p['pin']==prior['pin'] and p['quotes']==prior['quotes'] and p['winner']==prior['winner']
   assert db.read_bytes()==before
   assert p['execution']['routesExecuted']==65 and p['execution']['routesReused']==0 and 1<=p['execution']['workersUsed']<=workers
  chosen=r.call(d,'compare',project,'--fresh')
  assert chosen['pin']==prior['pin'] and chosen['quotes']==prior['quotes']
  assert r.call(d,'replay',project,chosen['id'])['pin']==chosen['pin']
  again=r.call(d,'compare',project)
  assert again['pin']==chosen['pin'] and again['execution']['routesExecuted']==0 and again['execution']['workersUsed']==0 and again['execution']['routesReused']==65
  b=r.call(d,'approve',project,again['id'],again['winner'],'select')
  assert r.state(db,'sqlite')==(r.oracle(routes[again['winner']-1]),1)
  assert r.call(d,'recover',project,again['id'],'adopt','select')==b
  u=r.call(d,'undo',project,again['id'],'reverse','select')
  assert r.call(d,'recover',project,again['id'],'undo','reverse')==u and r.state(db,'sqlite')==(r.INITIAL,2)
  before=db.read_bytes()
  for value in (0,9,-1,True,'4',1.5,None):
   plan['workers']=value;r.write(file,plan)
   r.call(d,'compare',project,fail=True);assert db.read_bytes()==before
  # Worker-side error is an evaluation failure before new history or mutation.
  plan['workers']=4;r.write(file,plan)
  p=d/'dispatch.py';src=p.read_text();p.write_text('def run(db,app):\n raise ValueError("worker failure")')
  assert 'worker failure'in r.call(d,'compare',project,'--fresh',fail=True)
  assert db.read_bytes()==before
  p.write_text('import os\ndef run(db,app):os._exit(17)\n')
  r.call(d,'compare',project,'--fresh',fail=True);assert db.read_bytes()==before
  p.write_text(src)
  # More substantial independent workload: split naturally CPU-heavy SQL
  # aggregation over synthetic ordinary inventory rows, not a delay loop.
  d2=root/'inventory';db2,p2=r.seed(d2,'sqlite')
  with sqlite3.connect(db2)as c:
   c.execute('CREATE TABLE items(id INTEGER PRIMARY KEY,quantity INTEGER)')
   c.executemany('INSERT INTO items VALUES(?,?)',((i,i%97)for i in range(1,3001)))
  app=d2/'app.py';app.write_text(app.read_text().replace('tables=["stock"];write=tables','tables=["stock","items"];write=["stock"]'))
  # Use a deterministic SQL calculation as a policy input. The result is
  # exact Python-oracle equivalent and stored in each 64-route review.
  original={n:(d2/(n+'.py')).read_text()for n in ('receive','reserve','dispatch')}
  p2['routes']=routes[:24];f=d2/'plan.json'
  print('65 routes, prior replay, 1/2/4/8-worker identical pins, full reuse, explicit adoption/recovery/undo, seven bad counts, child exception and abrupt worker exit PASS')
  for window in (30,240):
   want=sum((i%97)*(j%97)for i in range(1,3001)for j in range(i,min(3001,i+window+1)))
   for n,source in original.items():
    p=d2/(n+'.py')
    query=f'SELECT sum(a.quantity*b.quantity) FROM items a JOIN items b ON b.id BETWEEN a.id AND a.id+{window}'
    p.write_text(source.replace('def run(db,app):',f'def run(db,app):\n assert db.execute({query!r}).fetchone()[0] == {want}\n '))
   samples={1:[],4:[]};first=None
   for k in range(3):
    for workers in ([1,4]if k%2==0 else [4,1]):
     p2['workers']=workers;r.write(f,p2);t=time.perf_counter();x=r.call(d2,'preview','sqlite',db2,f);samples[workers].append((time.perf_counter()-t)*1000)
     if first is None:first=x
     assert x['pin']==first['pin'] and x['quotes']==first['quotes']
     if workers==4:assert x['execution']['workersUsed']>1,x['execution']
   print('Ordinary relational inventory: 25 routes, window',window,'serial/4-worker median ms',*[round(statistics.median(samples[n]),2)for n in (1,4)],'same exact pin and quotes; end-to-end CLI')
  d3=root/'json';j,p3=r.seed(d3,'json');p3['workers']=2;r.write(d3/'plan.json',p3);r.call(d3,'preview','json',j,d3/'plan.json',fail=True)
if __name__=='__main__':main()

"""Local JSON and SQLite policy routes, against one independent stock oracle."""
import itertools,json,sqlite3,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT
ROUTES=[['receive','reserve','dispatch'],['reserve','dispatch','receive'],['receive','reserve','dispatch','receive','reserve','dispatch'],['dispatch'],['receive','receive']]
INITIAL=[7,0,0] # on hand, reserved, shipped
def oracle(route):
 on,res,shipped=INITIAL
 for op in route:
  if op=='receive':on+=5
  elif op=='reserve':res+=min(8,on-res)
  elif op=='dispatch':on-=res;shipped+=res;res=0
 return [on,res,shipped]
def score(a):return a[2]*100-a[0]
def call(root,*args,base=ROOT,fail=False):
 cmd=[str(base/'sdk/janus'),'compose',*map(str,args),'--full']
 r=subprocess.run(cmd,cwd=root,capture_output=True,text=True,timeout=30)
 if fail:
  assert r.returncode!=0 and not r.stdout,(cmd,r)
  return r.stderr
 assert r.returncode==0,(cmd,r.stderr)
 return json.loads(r.stdout)
def write(path,data):path.write_text(json.dumps(data))
def seed(d,kind):
 d.mkdir()
 if kind=='json':
  write(d/'stock.json',{'revision':0,'stock':INITIAL,'metadata':'unchanged'})
  (d/'score.mjs').write_text('export default s=>({value:100*s.stock[2]-s.stock[0]})')
  transforms={
   'receive':'a[0]+=5',
   'reserve':'a[1]+=Math.min(8,a[0]-a[1])',
   'dispatch':'a[0]-=a[1];a[2]+=a[1];a[1]=0'
  }
  for name,body in transforms.items():
   (d/f'{name}.mjs').write_text('export default s=>{const a=[...s.stock];'+body+';return a}')
  plan={'schema':'compose.json/1','write':'stock','score':'score.mjs','metric':'value','order':'max',
        'policies':{n:n+'.mjs' for n in transforms}}
  data=d/'stock.json'
 else:
  data=d/'stock.db'
  with sqlite3.connect(data) as db:
   db.executescript('CREATE TABLE epoch(id INTEGER PRIMARY KEY,revision INTEGER);INSERT INTO epoch VALUES(1,0);CREATE TABLE stock(id INTEGER PRIMARY KEY,onhand INTEGER,reserved INTEGER,shipped INTEGER);INSERT INTO stock VALUES(1,7,0,0)')
  (d/'app.py').write_text('tables=["stock"];write=tables;metric="value";order="max"\ndef score(db):\n a,b,c=db.execute("SELECT onhand,reserved,shipped FROM stock").fetchone();return dict(ok=0<=b<=a,value=c*100-a)\n')
  transforms={'receive':'onhand=onhand+5','reserve':'reserved=reserved+min(8,onhand-reserved)','dispatch':'onhand=onhand-reserved,shipped=shipped+reserved,reserved=0'}
  for name,body in transforms.items():
   (d/f'{name}.py').write_text(f'def run(db,app):db.execute("UPDATE stock SET {body}")\n')
  plan={'schema':'compose.sqlite/1','app':'app.py','policies':[n+'.py' for n in transforms]}
 write(d/'plan.json',plan)
 return data,plan
def state(data,kind):
 if kind=='json':
  a=json.loads(data.read_text());return a['stock'],a['revision']
 with sqlite3.connect(data) as db:return list(db.execute('SELECT onhand,reserved,shipped FROM stock').fetchone()),db.execute('SELECT revision FROM epoch').fetchone()[0]
def check(kind,root):
 d=root/kind;data,plan=seed(d,kind);file=d/'plan.json';project=d/'project.json'
 # Real prior release creates and archives default pairwise routes.
 call(d,'init',kind,data,file,project,base=BASE)
 prior=call(d,'compare',project,base=BASE)
 old_bundle=call(d,'export',project,prior['id'],base=BASE)
 assert call(d,'replay',project,prior['id'])['pin']==prior['pin']
 assert call(d,'export',project,prior['id'])==old_bundle
 # Explicit routes replace the default generated route set; current remains row 0.
 plan['routes']=ROUTES;write(file,plan)
 before=state(data,kind)
 preview=call(d,'preview',kind,data,file)
 assert state(data,kind)==before==(INITIAL,0)
 r=call(d,'compare',project)
 assert r['pin']==preview['pin'] and len(r['quotes'])==len(ROUTES)+1
 want=[score(INITIAL),*[score(oracle(x))for x in ROUTES]]
 assert [q['value']for q in r['quotes']]==want,(kind,r['quotes'],want)
 assert [q['strategy']for q in r['quotes']]==['current',*['+'.join(x) for x in ROUTES]]
 assert r['winner']==max(range(1,len(want)),key=lambda i:want[i])
 assert state(data,kind)==before
 # Identical new review reuses previous routes, including the repeated policy.
 again=call(d,'compare',project)
 assert again['quotes']==r['quotes'] and len(again['reused'])==len(want)
 # A source edit invalidates only routes that actually call that source.
 policy=d/('reserve.mjs' if kind=='json' else 'reserve.py')
 policy.write_text(policy.read_text()+('\n// review revision\n' if kind=='json' else '\n# review revision\n'))
 changed=call(d,'compare',project)
 assert changed['quotes']==again['quotes'] and changed['pin']!=again['pin']
 expect=['current',*['+'.join(x)for x in ROUTES if 'reserve' not in x]]
 assert changed['reused']==expect,(kind,changed['reused'],expect)
 # Reordering routes reuses the exact outcomes but changes their indices.
 plan['routes']=ROUTES[::-1];write(file,plan)
 reordered=call(d,'compare',project)
 assert reordered['quotes']==[changed['quotes'][0],*changed['quotes'][1:][::-1]]
 assert len(reordered['reused'])==len(want)
 # Restore order for a saved choice.
 plan['routes']=ROUTES;write(file,plan)
 again=call(d,'compare',project)
 dif=call(d,'diff',project,again['id'],again['winner'])
 assert call(d,'replay',project,again['id'])['pin']==again['pin']
 # Apply exactly the saved result, not a changed plan; reconstruct via the other entry points.
 plan['routes']=[['dispatch']];write(file,plan)
 approved=call(d,'approve',project,again['id'],again['winner'],'route-approve')
 assert state(data,kind)==(oracle(ROUTES[again['winner']-1]),1)
 assert approved==call(d,'recover',project,again['id'],'adopt','route-approve')
 undo=call(d,'undo',project,again['id'],'route-undo','route-approve')
 assert undo['parent']==approved['id'] and undo==call(d,'recover',project,again['id'],'undo','route-undo')
 assert state(data,kind)==(INITIAL,2)
 # Reject malformed plans before producing a new review.
 n=len(call(d,'history',project))
 for invalid in (None,[],[[]],[['missing']],[['receive'],['receive']],[['receive']*13],[['receive']]*65,'receive',[['receive',7]]):
  plan['routes']=invalid;write(file,plan)
  call(d,'compare',project,fail=True)
  assert state(data,kind)==(INITIAL,2) and len(call(d,'history',project))==n
 names=['receive','reserve','dispatch']
 many=[list(x)for depth in range(1,5)for x in itertools.product(names,repeat=depth)][:63]
 many.append(names*4)
 plan['routes']=many;write(file,plan)
 preview=call(d,'preview',kind,data,file)
 assert len(preview['quotes'])==65
 assert [q['value']for q in preview['quotes']]==[score(INITIAL)]+[score(oracle(x))for x in many]
 assert state(data,kind)==(INITIAL,2) and len(call(d,'history',project))==n
 print(kind,': 64 routes including 12-stage sequence pass')
 print(kind,': legacy replay, explicit routes, independent score/order, reuse, saved adoption, keyed recovery and undo, nine invalid plans, source-bound selective reuse and route reorder PASS')
def main():
 with tempfile.TemporaryDirectory(prefix='janus-route-') as tmp:
  for kind in ('json','sqlite'):check(kind,Path(tmp))
if __name__=='__main__':main()

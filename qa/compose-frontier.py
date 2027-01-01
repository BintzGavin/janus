"""Independent nondominated outcomes on actual persisted business comparisons."""
import importlib.util,json,pathlib,sqlite3,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE=pathlib.Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT
spec=importlib.util.spec_from_file_location('routes',ROOT/'qa/compose-routes.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
ROUTES=[['receive'],['dispatch'],['reserve'],['receive','reserve'],['receive','reserve','dispatch'],['reserve','dispatch'],['receive','receive'],['reserve','dispatch','receive'],['receive','reserve','dispatch','receive']]
def check(kind,w):
 d=w/kind;data,plan=r.seed(d,kind);file=d/'plan.json';project=d/'project.json';obj=d/'objectives.json'
 plan['routes']=ROUTES
 if kind=='json':
  (d/'score.mjs').write_text('export default s=>({ship:s.stock[2],remaining:s.stock[0],reserved:s.stock[1]})')
  plan.update(metric='ship',maximum={'remaining':14})
 else:
  (d/'app.py').write_text('tables=["stock"];write=tables;metric="ship";order="max";maximum={"remaining":14}\ndef score(db):\n a,b,c=db.execute("SELECT onhand,reserved,shipped FROM stock").fetchone();return dict(ok=0<=b<=a and (a-b>=1 or b==0),ship=c,remaining=a,reserved=b)\n')
 r.write(file,plan);r.call(d,'init',kind,data,file,project,base=BASE)
 old=r.call(d,'compare',project,base=BASE)
 b=r.call(d,'export',project,old['id'],base=BASE)
 states=[r.INITIAL,*[r.oracle(x)for x in ROUTES]]
 # Independent data-domain oracle, including original feasibility constraint.
 metrics=[dict(ship=x[2],remaining=x[0],reserved=x[1])for x in states]
 allowed=[m['remaining']<=14 and (i==0 or states[i]!=r.INITIAL) and (kind=='json' or states[i][0]-states[i][1]>=1 or states[i][1]==0)for i,m in enumerate(metrics)]
 # Archive-only comparison: all old policy paths and JSON score source vanish.
 for p in d.glob('*.mjs'if kind=='json'else '*.py'):
  if p.name!='app.py':p.unlink()
 file.unlink()
 data_before=data.read_bytes()
 history=r.call(d,'history',project)
 def oracle(objectives):
  # Intentionally use signed normalized vectors, not implementation pairwise comparison.
  values=[tuple(m[k] if order=='max'else -m[k]for k,order in objectives.items())for m in metrics]
  witnesses=[]
  for i,x in enumerate(values):
   witnesses.append(next((j for j,y in enumerate(values)if allowed[j] and y!=x and all(a>=c for a,c in zip(y,x))),None)if allowed[i]else None)
  return [i for i in range(len(values))if allowed[i] and witnesses[i] is None],witnesses
 for objectives in ({'ship':'max','remaining':'max'},{'ship':'max','reserved':'min'},{'remaining':'max'},{'ship':'min'},{'ship':'max','remaining':'min','reserved':'min'}):
  r.write(obj,objectives)
  result=r.call(d,'frontier',project,old['id'],obj)
  ids,witnesses=oracle(objectives)
  assert result['id']==old['id'] and result['pin']==old['pin'] and result['revision']==old['revision']
  assert result['objectives']==objectives and result['frontier']==ids,(kind,objectives,result,ids)
  assert [x['dominatedBy']for x in result['rows']]==witnesses
  assert [x['considered']for x in result['rows']]==allowed
  assert [x['adoptable']for x in result['rows']]==[v and i!=0 for i,v in enumerate(allowed)]
  assert [x['metrics']for x in result['rows']]==[{k:m[k]for k in objectives}for m in metrics]
  assert data.read_bytes()==data_before and r.call(d,'history',project)==history
  # Direct Python SDK is the same read-only implementation, including pin.
  if kind=='sqlite':
   sys.path.insert(0,str(ROOT/'sdk'))
   from janus_compose import Session
   owner=json.loads(project.read_text())['owner']
   with sqlite3.connect(data)as db:
    s=Session(db,d/'app.py',owner=owner)
    try:assert s.frontier(old['id'],objectives)==result
    finally:s.close()
 for invalid in ({},[],None,{'ship':'ascending'},{'missing':'min'},{'ship':True},{'ok':'max'},{'ship':'min','unknown':'max'},dict.fromkeys([str(i)for i in range(9)],'max')):
  r.write(obj,invalid);r.call(d,'frontier',project,old['id'],obj,fail=True)
  assert data.read_bytes()==data_before and r.call(d,'history',project)==history
 r.write(obj,{'ship':'max','remaining':'max'})
 before=r.call(d,'frontier',project,old['id'],obj)
 assert len(before['frontier'])>=2 and 1 in before['frontier'] and 4 in before['frontier']
 # Explicit selection through ordinary approval, not by computing the frontier.
 index=before['frontier'][-1];assert index>0
 receipt=r.call(d,'approve',project,old['id'],index,'frontier-selection')
 assert r.state(data,kind)==(states[index],1)
 assert r.call(d,'recover',project,old['id'],'adopt','frontier-selection')==receipt
 # Historical tradeoffs remain useful after advancing state; no new authority.
 assert r.call(d,'frontier',project,old['id'],obj)==before
 r.call(d,'undo',project,old['id'],'undo-frontier','frontier-selection')
 assert r.state(data,kind)==(r.INITIAL,2)
 assert r.call(d,'export',project,old['id'])==b
 print(kind,'five objective sets, all ten rows and dominance witnesses, ties, veto/limit exclusion, nine invalid controls, old archive read-only, explicit adoption/recovery/undo PASS')
def main():
 with tempfile.TemporaryDirectory()as tmp:
  for kind in ('json','sqlite'):check(kind,pathlib.Path(tmp))
if __name__=='__main__':main()

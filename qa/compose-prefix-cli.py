"""Actual persisted JSON routes and the opt-in prefix evaluation path."""
import importlib.util,json,pathlib,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE=pathlib.Path(sys.argv[1]).resolve()if len(sys.argv)>1 else ROOT
spec=importlib.util.spec_from_file_location('routes',ROOT/'qa/compose-routes.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
def main():
 with tempfile.TemporaryDirectory(prefix='janus-prefix-cli-')as tmp:
  root=pathlib.Path(tmp)
  d=root/'json';data,plan=r.seed(d,'json');project=d/'project.json'
  plan['routes']=r.ROUTES;file=d/'plan.json';r.write(file,plan)
  r.call(d,'init','json',data,file,project,base=BASE)
  old=r.call(d,'compare',project,base=BASE)
  assert r.call(d,'replay',project,old['id'])['pin']==old['pin']
  plan['prefixReuse']=True;r.write(file,plan)
  before=data.read_bytes()
  p=r.call(d,'preview','json',data,file)
  assert data.read_bytes()==before
  a=r.call(d,'compare',project,'--fresh')
  assert a['quotes']==old['quotes']==p['quotes'] and a['pin']==p['pin']
  assert a['execution']['steps']+a['execution']['skippedPrefixSteps']==sum(map(len,r.ROUTES))
  assert a['execution']['skippedPrefixSteps']>0 and 'execution'in p
  assert r.call(d,'replay',project,a['id'])['pin']==a['pin']
  # Next exact review reuses the entire route rather than re-executing it.
  b=r.call(d,'compare',project)
  assert b['quotes']==a['quotes'] and b['execution']['steps']==0
  assert b['execution']['skippedWholeRouteSteps']==sum(map(len,r.ROUTES))
  approved=r.call(d,'approve',project,b['id'],b['winner'],'chosen')
  assert r.state(data,'json')==(r.oracle(r.ROUTES[b['winner']-1]),1)
  assert r.call(d,'recover',project,b['id'],'adopt','chosen')==approved
  undone=r.call(d,'undo',project,b['id'],'reverse','chosen')
  assert undone['parent']==approved['id'] and r.state(data,'json')==(r.INITIAL,2)
  assert r.call(d,'recover',project,b['id'],'undo','reverse')==undone
  d2=root/'sqlite';db,p2=r.seed(d2,'sqlite');p2['prefixReuse']=True;r.write(d2/'plan.json',p2)
  before=db.read_bytes();r.call(d2,'preview','sqlite',db,d2/'plan.json',fail=True);assert db.read_bytes()==before
  print('Prior explicit-route replay, actual prefix compare/preview and saved adoption/recovery/undo, whole-route reuse, SQLite option rejection PASS')
if __name__=='__main__':main()

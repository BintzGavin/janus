"""Expand exact saved branch sources without live business writes, both providers."""
import importlib.util,json,pathlib,sys,tempfile,sqlite3
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE=pathlib.Path(sys.argv[1]).resolve()if len(sys.argv)>1 else ROOT
spec=importlib.util.spec_from_file_location('routes',ROOT/'qa/compose-routes.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
def check(kind,w):
 d=w/kind;data,plan=r.seed(d,kind);file=d/'plan.json';project=d/'project.json';suffix=d/'suffix.json'
 parent_route=['receive','reserve']
 plan['routes']=[parent_route,['dispatch'],['reserve']]
 if kind=='json':plan['prefixReuse']=True
 if kind=='sqlite':plan['workers']=2
 r.write(file,plan);r.call(d,'init',kind,data,file,project,base=BASE)
 old=r.call(d,'compare',project,base=BASE);b=r.call(d,'export',project,old['id'],base=BASE)
 assert r.call(d,'replay',project,old['id'])['pin']==old['pin']
 # Alter every source file and even remove the live plan. Extension must
 # take its policy implementations from the archived parent, not disk.
 names=('receive','reserve','dispatch')
 policy=d/('dispatch.mjs'if kind=='json'else'dispatch.py')
 original=policy.read_text();policy.write_text('invalid changed source')
 file.unlink()
 before=r.state(data,kind)
 suffixes=[['dispatch'],['receive','dispatch'],['reserve','dispatch']]
 r.write(suffix,suffixes)
 first=r.call(d,'extend',project,old['id'],1,suffix)
 candidates=[[],parent_route,*[parent_route+p for p in suffixes]]
 assert [q['value']for q in first['quotes']]==[r.score(r.oracle(x))for x in candidates]
 assert first['quotes'][1]==old['quotes'][1] and first['extension']=={'review':old['id'],'pin':old['pin'],'index':1}
 assert r.state(data,kind)==before==(r.INITIAL,0)
 assert r.call(d,'replay',project,first['id'])['pin']==first['pin']
 assert r.call(d,'export',project,old['id'])==b
 if kind=='sqlite':
  # Explicit Python SDK worker limit, no CLI plan required. Both SDK and
  # CLI yield identical evidence even though operational counters differ.
  sys.path.insert(0,str(ROOT/'sdk'))
  from janus_compose import Session
  owner=json.loads(project.read_text())['owner']
  with sqlite3.connect(data)as db:
   session=Session(db,d/'app.py',owner=owner)
   try:
    x=session.extend(old['id'],1,suffixes,workers=2)
    assert x['pin']==first['pin'] and x['quotes']==first['quotes'] and x['execution']['workersRequested']==2
   finally:session.close()
  assert r.state(data,kind)==before

 # Extend an extension, preserving exact original state and source.
 second_suffix=[['receive'],['reserve','dispatch']]
 r.write(suffix,second_suffix)
 second=r.call(d,'extend',project,first['id'],2,suffix)
 prefix=candidates[2]
 expanded=[[],prefix,*[prefix+p for p in second_suffix]]
 assert [q['value']for q in second['quotes']]==[r.score(r.oracle(x))for x in expanded]
 assert second['extension']=={'review':first['id'],'pin':first['pin'],'index':2}
 assert second['quotes'][1]==first['quotes'][2]
 assert r.call(d,'replay',project,second['id'])['pin']==second['pin']
 assert r.state(data,kind)==before
 # Validate malformed routes and invalid parent indices before any write.
 count=len(r.call(d,'history',project));data_before=data.read_bytes()
 for invalid in (None,[],[[]],[['unknown']],[['receive']]*2,[['receive']*11],[['receive']]*64,'receive',[[7]]):
  r.write(suffix,invalid)
  r.call(d,'extend',project,first['id'],2,suffix,fail=True)
  assert data.read_bytes()==data_before and len(r.call(d,'history',project))==count
 r.write(suffix,[['receive']])
 for idx in (0,999,-1):
  r.call(d,'extend',project,first['id'],idx,suffix,fail=True);assert data.read_bytes()==data_before
 # Same revision with out-of-band business drift also invalidates extension.
 if kind=='json':
  raw=json.loads(data.read_text());edited=dict(raw,stock=[8,0,0]);r.write(data,edited)
 else:
  raw=None
  with sqlite3.connect(data)as db:db.execute('UPDATE stock SET onhand=8')
 changed=data.read_bytes()
 r.call(d,'extend',project,first['id'],2,suffix,fail=True);assert data.read_bytes()==changed
 if kind=='json':r.write(data,raw)
 else:
  with sqlite3.connect(data)as db:db.execute('UPDATE stock SET onhand=7')
 assert r.state(data,kind)==before
 # Commit the full composed business delta exactly once, and reverse the
 # entire selection. The developer never adopts the intermediate branch.
 approved=r.call(d,'approve',project,second['id'],second['winner'],'take-branch')
 assert r.state(data,kind)==(r.oracle(expanded[second['winner']]),1)
 assert r.call(d,'recover',project,second['id'],'adopt','take-branch')==approved
 # Once live state has advanced, stale extension must fail.
 after=data.read_bytes();r.call(d,'extend',project,first['id'],2,suffix,fail=True);assert data.read_bytes()==after
 undone=r.call(d,'undo',project,second['id'],'undo-branch','take-branch')
 assert r.call(d,'recover',project,second['id'],'undo','undo-branch')==undone and r.state(data,kind)==(r.INITIAL,2)
 after=data.read_bytes();r.call(d,'extend',project,old['id'],1,suffix,fail=True);assert data.read_bytes()==after
 # Archived sources remain replayable independently of live revision.
 assert r.call(d,'replay',project,old['id'])['pin']==old['pin']
 assert r.call(d,'replay',project,second['id'])['pin']==second['pin']
 policy.write_text(original);r.write(file,plan)
 print(kind,'prior-engine replay; archived-source branch-of-branch; exact oracle; no intermediate adoption; 12 invalid controls; full commit/recovery/undo and stale revision/data rejection PASS')
def main():
 with tempfile.TemporaryDirectory(prefix='janus-extend-')as tmp:
  for kind in ('json','sqlite'):check(kind,pathlib.Path(tmp))
if __name__=='__main__':main()

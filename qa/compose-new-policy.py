"""Explore new policy source after a saved comparison; no early adoption."""
import importlib.util,json,pathlib,sqlite3,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE=pathlib.Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT
spec=importlib.util.spec_from_file_location('routes',ROOT/'qa/compose-routes.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
def check(kind,root):
 d=root/kind;data,plan=r.seed(d,kind);file=d/'plan.json';project=d/'project.json'
 plan['routes']=[['receive','reserve'],['dispatch']]
 if kind=='json':plan['prefixReuse']=True
 r.write(file,plan);r.call(d,'init',kind,data,file,project,base=BASE)
 old=r.call(d,'compare',project,base=BASE)
 b=r.call(d,'export',project,old['id'],base=BASE)
 assert r.call(d,'replay',project,old['id'])['pin']==old['pin']
 file.unlink()
 ext=d/'new';ext.mkdir()
 source=ext/'script'
 text=('export default s=>{const a=[...s.stock];a[0]-=a[1];a[2]+=a[1];a[1]=0;a[0]+=2;return a}' if kind=='json' else 'def run(db,app):db.execute("UPDATE stock SET onhand=onhand-reserved+2,shipped=shipped+reserved,reserved=0")')
 source.write_text(text)
 p=ext/'suffix.json'
 request={'routes':[['dispatch'],['replenish'],['replenish','reserve']], 'policies':{'replenish':'script'}}
 r.write(p,request)
 before=r.state(data,kind)
 first=r.call(d,'extend',project,old['id'],1,p)
 # Oracle uses independent simple arithmetic: receipt=12, reserved=8;
 # dispatch=4 remaining, new policy ships 8 and replenishes 2.
 expected=[[7,0,0],[12,8,0],[4,0,8],[6,0,8],[6,6,8]]
 assert [q['value'] for q in first['quotes']]==[r.score(x)for x in expected]
 assert first['quotes'][1]==old['quotes'][1] and first['extension']=={'review':old['id'],'pin':old['pin'],'index':1}
 assert r.state(data,kind)==before
 frozen=r.call(d,'export',project,first['id'])
 programs=frozen['spec']['programs']if kind=='json'else frozen['policies']
 assert programs['replenish']==text
 # Repeat through direct Python SDK with two actual workers.
 if kind=='sqlite':
  sys.path.insert(0,str(ROOT/'sdk'))
  from janus_compose import Session
  owner=json.loads(project.read_text())['owner']
  with sqlite3.connect(data)as db:
   s=Session(db,d/'app.py',owner=owner)
   try:
    x=s.extend(old['id'],1,dict(request,policies={'replenish':str(source)}),workers=2)
    assert x['pin']==first['pin'] and x['quotes']==first['quotes']
   finally:s.close()
 # Edit/delete new source after comparing: archived bytes must remain authoritative.
 source.unlink()
 assert r.call(d,'replay',project,first['id'])['pin']==first['pin']
 assert r.call(d,'export',project,old['id'])==b
 r.write(p,[['reserve'],['receive']])
 second=r.call(d,'extend',project,first['id'],3,p)
 assert [q['value'] for q in second['quotes']]==[r.score(x)for x in [[7,0,0],[6,0,8],[6,6,8],[11,0,8]]]
 assert second['quotes'][1]==first['quotes'][3]
 assert r.call(d,'replay',project,second['id'])['pin']==second['pin']
 # A new policy source is a new name, never a replacement of archived code.
 count=len(r.call(d,'history',project));original=data.read_bytes()
 for invalid in (
  {'routes':[['receive']], 'policies':{'receive':'script'}},
  {'routes':[['replenish']], 'policies':{'replenish':'script'}},
  {'routes':[['current']], 'policies':{'current':'script'}},
  {'routes':[['unseen']], 'policies':{'unseen':'missing'}},
  {'routes':[['unseen']], 'policies':{'unseen':7}},
  {'routes':[['dispatch']], 'policies':{'unused':'script'}},
  {'routes':[['dispatch']], 'policies':{}},
  {'routes':[['dispatch']], 'policies':{'x':'script'},'other':1},
 ):
  r.write(p,invalid);r.call(d,'extend',project,first['id'],3,p,fail=True)
  assert data.read_bytes()==original and len(r.call(d,'history',project))==count
 # Commit the full selected outcome once and recover/undo.
 approved=r.call(d,'approve',project,second['id'],2,'new-policy-adopt')
 assert r.state(data,kind)==([6,6,8],1)
 assert r.call(d,'recover',project,second['id'],'adopt','new-policy-adopt')==approved
 r.call(d,'undo',project,second['id'],'new-policy-undo','new-policy-adopt')
 assert r.state(data,kind)==([7,0,0],2)
 assert r.call(d,'replay',project,first['id'])['pin']==first['pin']
 assert r.call(d,'replay',project,second['id'])['pin']==second['pin']
 print(kind,'new named policy, independent outcome oracle, frozen original and new source, recursive branch, eight rejected inputs, adopt/recover/undo: PASS')
def main():
 with tempfile.TemporaryDirectory()as tmp:
  for kind in ('json','sqlite'):check(kind,pathlib.Path(tmp))
if __name__=='__main__':main()

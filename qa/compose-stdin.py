"""Native CLI file/direct input parity with an independent print-shop oracle."""
import argparse,itertools,json,pathlib,subprocess,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
SEED={'revision':11,'shop':'café 😀','queue':{'capacity':75,'pending':[
 {'id':'A','minutes':35,'priority':8,'local':True},
 {'id':'B','minutes':20,'priority':5,'local':False},
 {'id':'C','minutes':50,'priority':11,'local':False},
 {'id':'D','minutes':10,'priority':2,'local':True}
],'scheduled':[]}}
ORDERS={'rush':'(a,b)=>b.priority-a.priority||a.id.localeCompare(b.id)',
        'short':'(a,b)=>a.minutes-b.minutes||b.priority-a.priority||a.id.localeCompare(b.id)',
        'local':'(a,b)=>Number(b.local)-Number(a.local)||b.priority-a.priority||a.id.localeCompare(b.id)',
        'zeta':'(a,b)=>b.minutes-a.minutes||b.priority-a.priority||a.id.localeCompare(b.id)',
        'alpha':'(a,b)=>a.priority-b.priority||a.id.localeCompare(b.id)'}
def code(name):
 return "/* café 😀 */\nexport default s=>{const q=s.queue,j=q.pending.filter(x=>x.minutes<=q.capacity).sort("+ORDERS[name]+")[0];if(!j)return q;return {capacity:q.capacity-j.minutes,pending:q.pending.filter(x=>x.id!==j.id),scheduled:[...q.scheduled,j]}}\n"
SCORE="export default s=>({value:s.queue.scheduled.reduce((n,x)=>n+x.priority,0),minutes:s.queue.scheduled.reduce((n,x)=>n+x.minutes,0)})\n"
PLAN={'schema':'compose.json/1','write':'queue','score':SCORE,'metric':'value','order':'max','maximum':{'minutes':75},
      'policies':{n:code(n)for n in ('rush','short','local')},'prefixReuse':True}
def raw(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode('utf-8')
def write(p,obj):p.write_bytes(raw(obj))
def file_plan(d,plan):
 (d/'score.mjs').write_text(plan['score'],encoding='utf-8')
 names={}
 for n,source in plan['policies'].items():
  filename=n+'.mjs';(d/filename).write_text(source,encoding='utf-8');names[n]=filename
 f=d/'plan.json';write(f,{**plan,'score':'score.mjs','policies':names});return f
def call(launcher,*args,payload=None,fail=None,cwd=None):
 r=subprocess.run([str(launcher),'compose',*map(str,args)],input=payload,capture_output=True,cwd=cwd,timeout=30)
 if fail is not None:
  assert r.returncode==1 and not r.stdout,(args,r.returncode,r.stdout,r.stderr)
  error=json.loads(r.stderr)['error']
  if fail:assert fail in error,(args,fail,error)
  return error
 assert r.returncode==0,(args,r.returncode,r.stderr)
 return json.loads(r.stdout)
def oracle(route,edited=False):
 q=json.loads(raw(SEED['queue']))
 def rank(j,n):
  if n=='rush':return (j['priority']if edited else -j['priority'],j['id'])
  if n=='short':return (j['minutes'],-j['priority'],j['id'])
  if n=='local':return (not j['local'],-j['priority'],j['id'])
  if n=='zeta':return (-j['minutes'],-j['priority'],j['id'])
  return (j['priority'],j['id'])
 for n in route:
  candidates=[j for j in q['pending']if j['minutes']<=q['capacity']]
  if not candidates:continue
  j=min(candidates,key=lambda x:rank(x,n));q['pending'].remove(j);q['scheduled'].append(j);q['capacity']-=j['minutes']
 metrics=dict(value=sum(j['priority']for j in q['scheduled']),minutes=sum(j['minutes']for j in q['scheduled']))
 return dict(draft=q,metrics=metrics,eligible=bool(q['scheduled']),changed=bool(q['scheduled']),excess={})
def verify(bundle,routes,edited=False):
 assert len(bundle['variants'])==len(routes)+1
 for route,variant in zip([[]]+routes,bundle['variants']):
  assert variant==dict(label='+'.join(route)or'current',**oracle(route,edited)),(route,variant)
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--launcher',type=pathlib.Path,default=ROOT/'sdk/janus')
 ap.add_argument('--prior',type=pathlib.Path)
 a=ap.parse_args();cli=a.launcher.resolve();prior=(a.prior or a.launcher).resolve()
 with tempfile.TemporaryDirectory(prefix='janus-cli-stdin-')as directory:
  work=pathlib.Path(directory);sources=work/'sources';sources.mkdir();direct=work/'direct';direct.mkdir()
  state=work/'shop.json';write(state,SEED);plan=file_plan(sources,PLAN);project=work/'project.json'
  old=call(prior,'init','json',state,plan,project)
  original_descriptor=project.read_bytes()
  baseline=call(prior,'compare',project,'--fresh','--full')
  baseline_evidence=call(prior,'export',project,baseline['id'])
  names=list(PLAN['policies']);routes=[[n]for n in names]+[list(x)for x in itertools.permutations(names,2)]
  verify(baseline_evidence,routes);assert baseline_evidence['spec']['names']==['rush','short','local']
  # Native legacy launcher persisted actual review; candidate direct review
  # uses exact pins and preserves the plan declaration order across Python→Node.
  directReview=call(cli,'compare',project,'--stdin','--fresh','--full',payload=raw(PLAN),cwd=direct)
  assert directReview['pin']==baseline['pin']
  assert call(cli,'export',project,directReview['id'])==baseline_evidence
  assert call(cli,'replay',project,baseline['id'])['matches']is True
  assert call(prior,'replay',project,directReview['id'])['matches']is True
  summary=call(cli,'compare',project,'--stdin',payload=raw(PLAN),cwd=direct)
  assert summary['pin']==baseline['pin'] and 'rows'in summary and summary['winner']==baseline['winner'] and 'quotes'not in summary
  assert call(cli,'state',project)==SEED and not list(direct.iterdir())
  explicit={**PLAN,'routes':[['local','short'],['rush'],['short','local','rush']]}
  file_plan(sources,explicit)
  efile=call(prior,'compare',project,'--fresh','--full')
  edirect=call(cli,'compare',project,'--stdin','--fresh','--full',payload=raw(explicit),cwd=direct)
  assert efile['pin']==edirect['pin']
  verify(call(cli,'export',project,edirect['id']),explicit['routes'])
  file_plan(sources,PLAN)
  # Multiple new sources deliberately reversed alphabetically. Existing CLI
  # suffix transport sorts keys; stdin uses the same order for parity.
  suffix_routes=[['zeta'],['alpha'],['zeta','alpha']]
  for n in ('zeta','alpha'):(sources/(n+'.mjs')).write_text(code(n),encoding='utf-8')
  suffix_file=sources/'suffixes.json';write(suffix_file,{'routes':suffix_routes,'policies':{'zeta':'zeta.mjs','alpha':'alpha.mjs'}})
  suffix={'routes':suffix_routes,'policySources':{'zeta':code('zeta'),'alpha':code('alpha')}}
  index=2 # original short branch
  fileExt=call(prior,'extend',project,baseline['id'],index,suffix_file,'--full')
  ext=call(cli,'extend',project,baseline['id'],index,'--stdin','--full',payload=raw(suffix),cwd=direct)
  assert fileExt['pin']==ext['pin']
  e=call(cli,'export',project,ext['id']);assert e==call(prior,'export',project,fileExt['id'])
  assert e['spec']['extension']['pin']==baseline['pin'] and e['spec']['names']==names+['alpha','zeta']
  verify(e,[['short'],['short','zeta'],['short','alpha'],['short','zeta','alpha']])
  assert call(prior,'replay',project,ext['id'])['matches']is True
  # Array-only stdin suffixes match the existing file suffix contract, too.
  array_file=sources/'array.json';write(array_file,[['local']])
  array_file_review=call(prior,'extend',project,baseline['id'],index,array_file,'--full')
  array_direct=call(cli,'extend',project,baseline['id'],index,'--stdin','--full',payload=raw([['local']]))
  assert array_file_review['pin']==array_direct['pin']
  initial_files=[p for p in sources.iterdir()if p.name in ('plan.json','score.mjs','rush.mjs','short.mjs','local.mjs')]
  input_file_bytes=sum(p.stat().st_size for p in initial_files)
  extension_files=[suffix_file,sources/'zeta.mjs',sources/'alpha.mjs']
  extension_bytes=sum(p.stat().st_size for p in extension_files)
  for p in list(sources.iterdir()):p.unlink()
  sources.rmdir()
  # Direct CLI no longer needs the descriptor's historical plan path or any
  # source files; prior evidence/extension and fresh edited source still work.
  directAgain=call(cli,'compare',project,'--stdin','--full',payload=raw(PLAN),cwd=direct)
  assert directAgain['pin']==baseline['pin']
  changed={**PLAN,'policies':{**PLAN['policies'],'rush':code('alpha')}}
  edited=call(cli,'compare',project,'--stdin','--full',payload=raw(changed),cwd=direct)
  assert edited['pin']!=baseline['pin'] and 'short+local'in edited['reused'] and not any('rush'in x.split('+')for x in edited['reused'])
  verify(call(cli,'export',project,edited['id']),routes,True)
  assert call(cli,'replay',project,ext['id'])['matches'] is True
  # Exactly 240,000 bytes is accepted with harmless trailing whitespace;
  # over-limit, malformed and ambiguous inputs stop before any write.
  p=raw(PLAN)
  boundary=call(cli,'compare',project,'--stdin','--full',payload=p+b' '*(240_000-len(p)))
  assert boundary['pin']==baseline['pin']
  before=state.read_bytes();history=call(cli,'history',project)
  invalid=[
   (b'', 'expected JSON on stdin'),(b'{','Expecting'),(b'{"score":"one","score":"two"}','duplicate JSON key'),
   (b'{"policies":{"a":"one","a":"two"}}','duplicate JSON key'),(b'{"x":NaN}','finite JSON'),(b'\xff','utf-8'),(b'['*34+b'0'+b']'*34,'nested too deeply'),
   (p+b' '*(240_001-len(p)),'exceeds 240,000 bytes'),(b'[]','inline Compose plan object'),
   (raw({**PLAN,'workers':2}),'workers is available only for SQLite'),
   (raw({**PLAN,'score':'nonexistent.mjs'}),''),
   (raw({**PLAN,'routes':[['unknown']]}),'expected route')
  ]
  for payload,message in invalid:
   call(cli,'compare',project,'--stdin',payload=payload,fail=message)
   assert state.read_bytes()==before and call(cli,'history',project)==history
  call(cli,'extend',project,baseline['id'],index,'--stdin',payload=raw({'routes':suffix_routes,'policies':{'zeta':'zeta.mjs','alpha':'alpha.mjs'}}),fail='policySources')
  call(cli,'approve',project,ext['id'],2,'unauthorized-stdin','--stdin',payload=b'{}',fail='see janus compose help')
  call(cli,'compare',project,'--stdin','not-a-file',payload=raw(PLAN),fail='see janus compose help')
  call(cli,'extend',project,ext['id'],2,'--stdin',suffix_file,payload=raw(suffix),fail='see janus compose help')
  wrong=work/'wrong.json';write(wrong,{**json.loads(original_descriptor),'owner':'wrong-owner'})
  call(cli,'compare',wrong,'--stdin',payload=raw(PLAN),fail='different owner')
  assert project.read_bytes()==original_descriptor and state.read_bytes()==before and call(cli,'history',project)==history
  assert not list(direct.iterdir())
  # Explicit adoption must be on the latest saved review; compare/extend did
  # not apply anything. Old CLI recovers a new direct review's selected choice.
  assert call(cli,'state',project)==SEED
  choice=boundary['winner']
  adopted=call(cli,'approve',project,boundary['id'],choice,'authorised','--full')
  assert adopted['state']=={**SEED,'revision':12,'queue':oracle(routes[choice-1])['draft']}
  recovered=call(prior,'recover',project,boundary['id'],'adopt','authorised','--full')
  assert adopted==recovered
  undone=call(prior,'undo',project,boundary['id'],'reverse','authorised','--full')
  assert undone['state']=={**SEED,'revision':13}and call(cli,'recover',project,boundary['id'],'undo','reverse','--full')==undone
  # JSON-only new option: a real SQLite project keeps its legacy CLI path.
  sql=work/'relational';call(cli,'start','sqlite',sql)
  sql_project=sql/'project.json';sql_before=call(cli,'history',sql_project)
  call(cli,'compare',sql_project,'--stdin',payload=raw(PLAN),fail='existing JSON Compose project')
  call(cli,'extend',sql_project,sql_before[-1]['id'],1,'--stdin',payload=raw(suffix),fail='existing JSON Compose project')
  assert call(cli,'history',sql_project)==sql_before
  print('Actual native print-shop CLI: exact legacy/direct pins and independent outcomes, ordered policies, source edit/reuse, multi-source/array extension, prior launcher replay and receipt, malformed/oversized/owner/SQLite refusals PASS')
  print(json.dumps({'filePlan':{'files':len(initial_files),'bytes':input_file_bytes},'stdinPlan':{'files':0,'bytesWritten':0,'payloadBytes':len(raw(PLAN))},'fileExtension':{'files':len(extension_files),'bytes':extension_bytes},'stdinExtension':{'files':0,'bytesWritten':0,'payloadBytes':len(raw(suffix))}}))
if __name__=='__main__':main()

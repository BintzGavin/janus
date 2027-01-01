import assert from 'node:assert/strict'
import {mkdtempSync,writeFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {performance} from 'node:perf_hooks'
import {DatabaseSync} from 'node:sqlite'
const {compareScenarios,memorySession,sqliteDocumentSession}=await import(process.env.JANUS_COMPOSE_IMPORT||'../sdk/janus_compose.mjs')
const clone=structuredClone
const job=(id,minutes,priority)=>({id,minutes,priority})
const base=(capacity,jobs)=>({revision:0,contract:'repair-queue/1',capacity,work:{remaining:jobs,scheduled:[]}})
const cases=[
 {id:'normal',state:base(60,[job('A',20,8),job('B',20,6),job('C',15,4),job('D',10,2)])},
 {id:'scarce',state:base(35,[job('A',20,8),job('B',20,6),job('C',15,4),job('D',10,2)])},
 {id:'emergency',state:base(45,[job('A',30,12),job('B',20,7),job('C',10,3),job('D',10,1)])},
 {id:'surge',state:base(50,[job('A',30,10),job('B',25,9),job('C',20,7),job('D',10,4),job('E',5,1)])}
]
const score='export default s=>({served:s.work.scheduled.reduce((n,j)=>n+j.priority,0),overtime:Math.max(0,s.work.scheduled.reduce((n,j)=>n+j.minutes,0)-s.capacity)})'
function source(mode){return 'export default s=>{const mode='+JSON.stringify(mode)+';const candidates=[...s.work.remaining].sort((a,b)=>(mode==="cheap"?a.minutes-b.minutes:b.priority-a.priority)||(a.id<b.id?-1:a.id>b.id?1:0));const picked=[];let left=s.capacity-s.work.scheduled.reduce((n,j)=>n+j.minutes,0);while(picked.length<(mode==="aggressive"?3:2)&&candidates.length){const i=mode==="balanced"?candidates.findIndex(j=>j.minutes<=left):0;if(i<0)break;const j=candidates.splice(i,1)[0];picked.push(j);left-=j.minutes;}const ids=new Set(picked.map(j=>j.id));return {remaining:s.work.remaining.filter(j=>!ids.has(j.id)),scheduled:[...s.work.scheduled,...picked]}}'}
const plan={schema:'compose.json/1',write:'work',metric:'served',order:'max',score,
 policies:Object.fromEntries(['aggressive','balanced','cheap'].map(n=>[n,source(n)])),maximum:{overtime:0},routes:[['aggressive'],['balanced'],['cheap']]}
// Independent scanner, not the sort/find strategy code used by the evaluator.
function oracle(state,label){
 const work=clone(state.work);let left=state.capacity-work.scheduled.reduce((n,j)=>n+j.minutes,0)
 if(label!=='current')for(let n=0;n<(label==='aggressive'?3:2);n++){
  let best=-1
  for(let i=0;i<work.remaining.length;i++){
   const j=work.remaining[i];if(label==='balanced'&&j.minutes>left)continue
   const prev=work.remaining[best],key=label==='cheap'?j.minutes:-j.priority,old=prev?(label==='cheap'?prev.minutes:-prev.priority):Infinity
   if(best<0||key<old||(key===old&&j.id<prev.id))best=i
  }
  if(best<0)break;const j=work.remaining.splice(best,1)[0];work.scheduled.push(j);left-=j.minutes
 }
 const metrics={served:work.scheduled.reduce((n,j)=>n+j.priority,0),overtime:Math.max(0,-left)}
 return {draft:work,metrics,excess:metrics.overtime?{overtime:metrics.overtime}:{},changed:label!=='current',eligible:label!=='current'&&metrics.overtime===0}
}
// Baseline manual orchestration using today's public session API.
async function manual(p,cs){
 const out=[]
 for(const {id,state} of cs){
  const s=memorySession(state)
  try{const r=await s.compare(p,{reuse:false});out.push({id,pin:r.pin,quotes:r.quotes,evidence:s.evidence(r.id),winner:r.winner})}
  finally{s.close()}
 }
 return {cases:out,rows:manualMatrix(out)}
}
function manualMatrix(cs){
 return cs[0].quotes.map((q,index)=>{
  const pairs=cs.map(c=>{const a=c.quotes[index],b=c.quotes[0];return {id:c.id,value:a.served,baseline:b.served,relation:a.served>b.served?'better':a.served<b.served?'worse':'equal',feasible:!a.overtime,changed:a.changed,eligible:a.eligible,excess:a.excess}})
  let better=0,equal=0,worse=0,feasible=0,changed=0,eligible=0
  for(const p of pairs){if(p.relation==='better')better++;else if(p.relation==='worse')worse++;else equal++;if(p.feasible)feasible++;if(p.changed)changed++;if(p.eligible)eligible++}
  return {index,strategy:q.strategy,cases:pairs,better,equal,worse,feasible,changed,eligible,uniformlyFeasible:feasible===cs.length,improvesWithoutRegression:index>0&&feasible===cs.length&&better>0&&worse===0}
 })
}
const suite=(p,cs)=>compareScenarios(p,cs)
function equalManual(r,m){
 assert.deepEqual(r.rows,m.rows)
 for(let i=0;i<m.cases.length;i++){
  const a=r.cases[i],b=m.cases[i];assert.equal(a.id,b.id);assert.equal(a.pin,b.pin);assert.deepEqual(a.evidence,b.evidence);assert.deepEqual(a.quotes,b.quotes)
 }
}
const pristine=clone(cases),pinnedPlan=clone(plan),m=await manual(plan,cases),r=await suite(plan,cases)
assert.equal(r.schema,'compose.scenarios/1');assert.match(r.pin,/^[a-f0-9]{64}$/);assert.match(r.planPin,/^[a-f0-9]{64}$/);assert.equal(m.cases[0].winner,1);equalManual(r,m)
for(let i=0;i<cases.length;i++)for(const branch of r.cases[i].evidence.variants){const expected=oracle(cases[i].state,branch.label);assert.deepEqual(branch,{label:branch.label,...expected})}
const aggressive=r.rows[1],balanced=r.rows[2],cheap=r.rows[3]
assert.equal(aggressive.feasible,1);assert.equal(aggressive.improvesWithoutRegression,false);assert.equal(balanced.feasible,4);assert.equal(balanced.better,4);assert.equal(balanced.improvesWithoutRegression,true)
assert.ok(balanced.cases.every((c,i)=>c.value>cheap.cases[i].value));assert.deepEqual(cases,pristine);assert.deepEqual(plan,pinnedPlan)
assert.equal(Object.hasOwn(r,'winner'),false);assert.equal(r.cases.some(c=>Object.hasOwn(c,'owner')||Object.hasOwn(c,'review')),false)
assert.deepEqual(await suite(plan,cases),r)
const mutablePlan=clone(plan),mutableCases=clone(cases),pending=suite(mutablePlan,mutableCases)
mutablePlan.policies.balanced='export default s=>s.work';mutablePlan.routes[0][0]='cheap';mutableCases[0].state.work.remaining[0].priority=999
assert.deepEqual(await pending,r)
const tmp=mkdtempSync(join(tmpdir(),'janus-scenarios-'))
try{
 const filePlan={...plan,score:'score.mjs',policies:{}}
 writeFileSync(join(tmp,'score.mjs'),score)
 for(const [name,code]of Object.entries(plan.policies)){const f=name+'.mjs';filePlan.policies[name]=f;writeFileSync(join(tmp,f),code)}
 const file=join(tmp,'plan.json');writeFileSync(file,JSON.stringify(filePlan))
 assert.deepEqual(await suite(file,cases),r)
 const oneSnapshot=suite(file,cases);writeFileSync(join(tmp,'balanced.mjs'),'export default s=>s.work')
 assert.deepEqual(await oneSnapshot,r);const revised=await suite(file,cases);assert.notEqual(revised.planPin,r.planPin);assert.equal(revised.rows[2].changed,0)
 for(const bad of [[],[cases[0],cases[0]],Array.from({length:17},(_,i)=>({id:'case'+i,state:cases[0].state})),[{id:'bad',state:{...cases[0].state,_janus:{}}}],[{id:'bad',state:{...cases[0].state,revision:1.5}}],[cases[0],{id:'missing',state:{revision:0,capacity:10}}]])await assert.rejects(suite(plan,bad))
 await assert.rejects(suite(plan,[{id:'large',state:{...cases[0].state,extra:'x'.repeat(250000)}}]),/scenario case evidence exceeds review limit/)
 await assert.rejects(suite(plan,[{id:'a',state:{...cases[0].state,extra:'x'.repeat(300000)}},{id:'b',state:{...cases[1].state,extra:'x'.repeat(300000)}}]),/scenario state budget exceeded/)
 const broken={...plan,policies:{...plan.policies,balanced:'export default s=>{if(s.capacity===35)throw Error("scenario failure");return s.work}'}}
 await assert.rejects(suite(broken,cases),/scenario failure/);assert.deepEqual(cases,pristine)
 // Independently changed live owner. The suite itself supplies no authorization.
 const db=new DatabaseSync(join(tmp,'app.sqlite'));db.exec('CREATE TABLE documents(id TEXT PRIMARY KEY,body TEXT NOT NULL);CREATE TABLE unrelated(v TEXT);INSERT INTO unrelated VALUES(\'keep\')')
 db.prepare('INSERT INTO documents VALUES(?,?)').run('live',JSON.stringify(cases[0].state));db.prepare('INSERT INTO documents VALUES(?,?)').run('other','{"untouched":true}')
 let live=sqliteDocumentSession(db,{table:'documents',id:'live',create:true});const owner=live.owner
 try{
  live.update(s=>{s.capacity=35;s.work.remaining.push(job('E',15,9));s.revision++});const before=live.state();const original=r.cases[0]
  assert.throws(()=>live.approve(original.pin,2,'suite-not-owner'));assert.deepEqual(live.state(),before)
  const rechecked=await live.compareArchived(original.evidence,{expectedPin:original.pin,compatible:(a,b)=>a.contract===b.contract&&a.contract==='repair-queue/1'&&Array.isArray(a.work.remaining)&&Array.isArray(b.work.remaining)})
  assert.equal(rechecked.sourcePin,original.pin);assert.equal(rechecked.revision,before.revision);assert.notEqual(rechecked.id,original.pin);assert.deepEqual(live.state(),before);assert.equal((await live.replay(rechecked.id)).matches,true)
  const index=rechecked.quotes.findIndex(q=>q.strategy==='balanced'),expected=oracle(before,'balanced');assert.ok(index>0&&rechecked.quotes[index].eligible);assert.deepEqual(live.evidence(rechecked.id).variants[index].draft,expected.draft)
  const adopted=live.approve(rechecked.id,index,'case-suite-adopt');assert.deepEqual(adopted.state,{...before,revision:before.revision+1,work:expected.draft})
  live.close();live=sqliteDocumentSession(db,{table:'documents',id:'live',owner});assert.deepEqual(live.recover(rechecked.id,'adopt','case-suite-adopt'),adopted)
  const undone=live.undo(rechecked.id,'case-suite-undo','case-suite-adopt');assert.equal(undone.parent,adopted.id);assert.deepEqual(live.state(),{...before,revision:before.revision+2});assert.deepEqual(live.recover(rechecked.id,'undo','case-suite-undo'),undone)
  assert.equal(db.prepare('SELECT body FROM documents WHERE id=?').get('other').body,'{"untouched":true}');assert.equal(db.prepare('SELECT v FROM unrelated').get().v,'keep')
 }finally{live.close();db.close()}
}finally{rmSync(tmp,{recursive:true,force:true})}
// Actual paired orchestration timing; oracle verification outside timed section.
const times={manual:[],suite:[]}
for(let i=0;i<5;i++)for(const name of(i%2===0?['manual','suite']:['suite','manual'])){const start=performance.now(),v=await(name==='manual'?manual(plan,cases):suite(plan,cases));times[name].push(performance.now()-start);if(name==='manual')equalManual(r,v);else assert.deepEqual(v,r)}
const median=a=>a.slice().sort((x,y)=>x-y)[a.length>>1]
console.log(JSON.stringify({scenarioCount:cases.length,routeCount:r.rows.length,aggressiveFeasible:aggressive.feasible,balancedFeasible:balanced.feasible,
 manualPublicCalls:cases.length*4,suitePublicCalls:1,manualOrchestrationLines:manual.toString().split('\n').length+manualMatrix.toString().split('\n').length,suiteOrchestrationLines:suite.toString().split('\n').length,
 mediansMs:Object.fromEntries(Object.entries(times).map(([k,v])=>[k,Number(median(v).toFixed(3))])),checks:'exact case bundles/pins, independent scanner, one snapshot, bounds, fresh live keyed adoption/recovery/undo, unrelated rows'}))

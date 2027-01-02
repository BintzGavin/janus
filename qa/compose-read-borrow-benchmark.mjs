import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import crypto from 'node:crypto'
import {syncBuiltinESMExports} from 'node:module'
import {performance} from 'node:perf_hooks'
import inspector from 'node:inspector'
import {promisify} from 'node:util'
// Deterministic test-only owner/nonce makes receipt/journal hashes comparable.
let sequence=0
crypto.randomUUID=()=>{const s=(++sequence).toString(16).padStart(32,'0');return s.slice(0,8)+'-'+s.slice(8,12)+'-'+s.slice(12,16)+'-'+s.slice(16,20)+'-'+s.slice(20)}
syncBuiltinESMExports()
const {memorySession,asyncDocumentSession,sqliteTableProjectionStore}=await import('../sdk/janus_compose.mjs')
const digest=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex')
const depths=[1,5,15]
const median=xs=>[...xs].sort((a,b)=>a-b)[Math.floor(xs.length/2)]
const canonicalSummary=x=>JSON.stringify(x)
function fixture(name,count,mode){
  const db=new DatabaseSync(':memory:')
  db.exec(`CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT,WITHOUT ROWID;
  CREATE TABLE scope(id TEXT PRIMARY KEY,rev INTEGER NOT NULL);
  CREATE TABLE items(scope TEXT,id INTEGER,units INTEGER NOT NULL,priority INTEGER NOT NULL,chosen INTEGER NOT NULL CHECK(chosen>=0 AND chosen<=units),label TEXT NOT NULL,PRIMARY KEY(scope,id));
  INSERT INTO scope VALUES('main',0),('other',9);
  INSERT INTO items VALUES('other',1,99,99,9,'other tenant');
  INSERT INTO janus_projection_journal VALUES('other','{"unrelated":true}');`)
  for(let i=0;i<count;i++)db.prepare('INSERT INTO items VALUES(?,?,?,?,?,?)').run('main',i,4+(i*13)%23,1+(i*7)%19,0,(name==='library'?'loan':'job')+'-'+i)
  const storage=sqliteTableProjectionStore(db,{resource:'main',revision:{table:'scope',keyColumn:'id',key:'main',column:'rev'},collections:{rows:{table:'items',scopeColumn:'scope',scopeValue:'main',keyColumn:'id',fields:['id','units','priority','chosen','label'],writable:['chosen']}}})
  const score=name==='library'?'export default s=>({score:s.rows.reduce((n,r)=>n+r.chosen,0),cost:s.rows.reduce((n,r)=>n+r.chosen*r.priority,0)})':'export default s=>({score:s.rows.reduce((n,r)=>n+r.chosen*r.priority,0),cost:s.rows.reduce((n,r)=>n+r.chosen,0)})'
  const policy=n=>name==='library'?'export default s=>s.rows.map(r=>({...r,chosen:Math.min(r.units,'+n+')}))':'export default s=>s.rows.map(r=>({...r,chosen:Math.min(r.units,Math.max(0,Math.floor((r.priority+'+n+')/4)))}))'
  const ns=name==='library'?[1,3,5]:[1,5,9]
  const plan={schema:'compose.json/1',write:'rows',score,metric:'score',order:'max',policies:{small:policy(ns[0]),balanced:policy(ns[1]),large:policy(ns[2])},routes:[['small'],['balanced'],['large']]}
  const expected=rows=>rows.map(r=>({...r,chosen:name==='library'?Math.min(r.units,3):Math.min(r.units,Math.max(0,Math.floor((r.priority+5)/4)))}))
  return {db,storage,plan,expected,mode}
}
async function timed(fn){const t=performance.now(),cpu=process.cpuUsage();const v=await fn();const d=process.cpuUsage(cpu);return [v,[performance.now()-t,(d.user+d.system)/1000]]}
async function exercise(name,count,mode,{profile=false,counts=false}={}){
  const {db,storage,plan,expected}=fixture(name,count,mode),initial=(await storage.read()).state
  let session=mode==='memory'?memorySession(initial):await asyncDocumentSession(storage,{create:true})
  let r=await session.compare(plan,{reuse:false}),ids=[r.id],pins=[r.pin],timings={}
  const prof=profile?new inspector.Session():null
  if(prof)prof.connect()
  try{
    for(const depth of depths){
      while(ids.length<depth){r=await session.compare(plan);ids.push(r.id);pins.push(r.pin)}
      const batch={}
      if(prof&&depth===15){await promisify(prof.post.bind(prof))('Profiler.enable');await promisify(prof.post.bind(prof))('Profiler.start')}
      const countMap={}
      for(const [label,fn,n] of [['state',()=>session.state(),5],['evidence',()=>session.evidence(r.id),5],['history',()=>session.history(),5],['reuse',()=>session.compare(plan),1],['fresh',()=>session.compare(plan,{reuse:false}),1]]){
        const samples=[]
        for(let i=0;i<n;i++){
          let original
          if(counts&&depth===15){
            original=globalThis.structuredClone
            const stats={review:0,forest:0,details:0,state:0,other:0}
            globalThis.structuredClone=(v,...args)=>{
              const key=v?.plan&&v?.id?'review':Array.isArray(v)&&v.length&&v[0]?.plan?'forest':v?.inputs&&v?.before?'details':v?.rows&&typeof v.revision==='number'?'state':'other'
              stats[key]++;return original(v,...args)
            };countMap[label]=stats
          }
          let v,t
          try{[v,t]=await timed(fn)}finally{if(original)globalThis.structuredClone=original}
          samples.push(t)
          if(label==='state')assert.deepEqual(v,initial)
          if(label==='evidence')assert.equal(v.variants.length,4)
          if(label==='history')assert.equal(v.length,ids.length)
          if(label==='reuse'||label==='fresh'){r=v;assert.equal(r.winner,3);ids.push(r.id);pins.push(r.pin)}
        }
        batch[label]=samples
      }
      if(prof&&depth===15){const {profile}=await promisify(prof.post.bind(prof))('Profiler.stop');const map=new Map(profile.nodes.map(n=>[n.id,n.callFrame]));let hits={};for(let j=0;j<profile.samples.length;j++){const f=map.get(profile.samples[j]);const key=f.functionName+' '+f.url.split('/').at(-1)+':'+(f.lineNumber+1);hits[key]=(hits[key]??0)+(profile.timeDeltas[j]??0)};batch.profile=Object.entries(hits).sort((a,b)=>b[1]-a[1]).slice(0,15)}
      if(counts&&depth===15)batch.cloneCounts=countMap
      timings[depth]=batch
    }
    const evidence=await session.evidence(r.id)
    assert.equal((await session.replay(r.id)).matches,true)
    // A separately retained ordinary application state edit invalidates review.
    if(mode==='memory')session.update(s=>{s.rows[0].units++;s.revision++})
    else db.exec("UPDATE items SET units=units+1 WHERE scope='main' AND id=0")
    const changed=await session.state()
    await assert.rejects(async()=>session.approve(r.id,2,'stale'))
    r=await session.compare(plan);const a=await session.approve(r.id,2,'choice')
    assert.deepEqual(a.state,{revision:changed.revision+1,rows:expected(changed.rows)})
    assert.deepEqual(await session.recover(r.id,'adopt','choice'),a)
    const u=await session.undo(r.id,'reverse','choice');assert.equal(u.parent,a.id);assert.deepEqual(u.state,{...changed,revision:changed.revision+2})
    assert.deepEqual(await session.recover(r.id,'undo','reverse'),u)
    const journal=mode==='memory'?await session.history():JSON.parse(db.prepare("SELECT body FROM janus_projection_journal WHERE resource='main'").get().body)
    assert.equal(db.prepare("SELECT chosen FROM items WHERE scope='other'").get().chosen,9)
    assert.equal(db.prepare("SELECT body FROM janus_projection_journal WHERE resource='other'").get().body,'{"unrelated":true}')
    return {name,count,mode,timings,proof:{ids,pins,evidence:digest(evidence),journal:digest(journal),receipt:digest([a,u]),historyBytes:Buffer.byteLength(JSON.stringify(journal))}}
  }finally{prof?.disconnect();session.close();db.close()}
}
const profile=process.argv.includes('--profile'),counts=process.argv.includes('--counts')
const t=performance.now(),cpu=process.cpuUsage(),cases=[]
for(const [name,count] of [['library',80],['work-orders',140]])for(const mode of ['memory','async'])cases.push(await exercise(name,count,mode,{profile,counts}))
const used=process.cpuUsage(cpu)
console.log(JSON.stringify({flag:process.env.JANUS_EXPERIMENTAL_COMPOSE_READ_BORROW??'0',batch:process.env.JANUS_EXPERIMENTAL_COMPOSE_BATCH_QUOTES??'0',elapsedMs:performance.now()-t,cpuMs:(used.user+used.system)/1000,rssKiB:process.resourceUsage().maxRSS,cases}))

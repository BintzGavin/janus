import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {createHash} from 'node:crypto'
import {mkdtempSync,rmSync,mkdirSync,readdirSync,readFileSync,writeFileSync,copyFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {resolve,join,dirname} from 'node:path'
import {pathToFileURL,fileURLToPath} from 'node:url'
import {apps,expected} from './compose-quote-batch-fixtures.mjs'
const root=dirname(fileURLToPath(import.meta.url)),sdk=resolve(process.argv[2]||join(root,'../sdk'))
const counts=process.argv.includes('--counts')
const tmp=mkdtempSync(join(tmpdir(),'janus-quote-batch-'))
const setting='JANUS_EXPERIMENTAL_COMPOSE_BATCH_QUOTES',oldEnv=process.env[setting]
const on=v=>{if(v)process.env[setting]='1';else delete process.env[setting]}
const sha=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex')
const frozen={maintenance:'23e1aea65470e1118754e065b484116b44342c26294669f23791b44336d921d8',inventory:'002de82f3aa9b058d3e0281ab40340f70aaff73abaf120dfed24552ebfaad410'}
for(const x of apps)assert.equal(sha(expected(x)),frozen[x.name])
let used=sdk,serial=0,originalClone=globalThis.structuredClone,clones=0
try{
 if(counts){
   // QA-only copy. Never change the engine hash or production sources.
   used=join(tmp,'instrumented');mkdirSync(used)
   for(const n of readdirSync(sdk))if(n.endsWith('.mjs'))copyFileSync(join(sdk,n),join(used,n))
   for(const name of ['compose_document.mjs','compose_async.mjs']){
     const file=join(used,name),s=readFileSync(file,'utf8')
     assert.equal(s.split('digest(s)').length,3)
     writeFileSync(file,s.replaceAll('digest(s)','(globalThis.__quoteBatchDigest++,digest(s))'))
   }
   globalThis.__quoteBatchDigest=0
   globalThis.structuredClone=function(value,...args){if(value?.scenario==='maintenance'||value?.scenario==='inventory')clones++;return originalClone(value,...args)}
 }
 const {documentSession,asyncDocumentSession,memorySession}=await import(pathToFileURL(join(used,'janus_compose.mjs')))
 const {sqliteDocumentStore}=await import(pathToFileURL(join(used,'janus_sqlite_document.mjs')))
 const {memoryProvider}=await import(pathToFileURL(join(used,'janus.mjs')))
 const all=[]
 function open(x,asyncMode){
   const file=join(tmp,'app-'+serial+++'.db'),db=new DatabaseSync(file)
   const peer=new DatabaseSync(file)
   db.exec('CREATE TABLE docs(id TEXT PRIMARY KEY,body TEXT NOT NULL);CREATE TABLE unrelated(v TEXT);INSERT INTO unrelated VALUES("keep")'.replace('VALUES("keep")',"VALUES('keep')"))
   db.prepare('INSERT INTO docs VALUES(?,?)').run('app',JSON.stringify(x.initial))
   const base=sqliteDocumentStore(db,{table:'docs',id:'app'})
   let reads=0,writes=0,atRead=0,conflict=false,lost=false
   const current=()=>JSON.parse(peer.prepare("SELECT body FROM docs WHERE id='app'").get().body)
   function edit(tag){const row=current();row.externalNote=tag;peer.prepare("UPDATE docs SET body=? WHERE id='app'").run(JSON.stringify(row))}
   function read(){reads++;if(reads===atRead){atRead=0;edit('fresh-read-drift')}return base.read()}
   function commit(p,n){writes++;if(conflict){conflict=false;edit('cas-drift')}const result=base.commit(p,n);if(lost&&result){lost=false;throw Error('actual committed acknowledgement lost')}return result}
   const store=asyncMode?{read:async()=>read(),commit:async(p,n)=>commit(p,n)}:{read,commit}
   const start=asyncMode?asyncDocumentSession:documentSession
   return {db,peer,current,store,start,readCount:()=>reads,writeCount:()=>writes,
       driftAfterSnapshot(){atRead=reads+2},conflict(){conflict=true},lose(){lost=true},
       close(){assert.equal(peer.prepare('SELECT v FROM unrelated').get().v,'keep');peer.close();db.close()}}
 }
 function sameOracle(x,r,bundle){
   const oracle=expected(x)
   assert.equal(r.winner,oracle.winner)
   assert.deepEqual(bundle.variants,oracle.variants)
   assert.equal(bundle.spec.base.scenario,x.name)
 }
 async function sample(x,enabled,rep){
   on(enabled);const h=open(x,x.name==='inventory');let s
   try{
     s=await h.start(h.store,{create:true});const first=await s.compare(x.plan)
     sameOracle(x,first,await s.evidence(first.id))
     const r0=h.readCount(),w0=h.writeCount(),d0=globalThis.__quoteBatchDigest||0,c0=clones
     const cpu=process.cpuUsage(),t=performance.now()
     const r=await s.compare(x.plan)
     const wall=performance.now()-t,usedCpu=process.cpuUsage(cpu),digests=(globalThis.__quoteBatchDigest||0)-d0,cloneCount=clones-c0
     assert.equal(h.readCount()-r0,2);assert.equal(h.writeCount()-w0,1)
     const b=await s.evidence(r.id)
     sameOracle(x,r,b);assert.equal(r.pin,first.pin);assert.notEqual(r.id,first.id)
     assert.equal(r.reused.length,63);assert.equal(r.execution.steps,0)
     return {name:x.name,enabled,rep,wallMs:wall,cpuMs:(usedCpu.user+usedCpu.system)/1000,digests,cloneCount,pin:r.pin,quotesHash:sha(r.quotes)}
   }finally{s?.close();h.close()}
 }
 // Actual generic callbacks stay ordered, independent and unbatched,
 // including a generic Proxy that rejects unexpected hidden property probes.
 for(const enabled of [false,true])for(const proxied of [false,true]){
   on(enabled);let observed=[]
   const app={view:s=>({revision:s.revision,n:s.n}),quote:(s,x)=>{observed.push([s.n,x.i]);s.n=99;x.i=999;return {ok:true,score:observed.at(-1)[1]}},apply(){throw Error('unused')},undo(){throw Error('unused')}}
   let probes=0
   const guarded=proxied?new Proxy(app,{
     get(target,key,receiver){if(typeof key==='symbol'){probes++;throw Error('unexpected generic symbol probe')}return Reflect.get(target,key,receiver)},
     has(target,key){if(typeof key==='symbol'){probes++;throw Error('unexpected generic symbol membership probe')}return Reflect.has(target,key)},
     getOwnPropertyDescriptor(target,key){if(typeof key==='symbol'){probes++;throw Error('unexpected generic descriptor probe')}return Reflect.getOwnPropertyDescriptor(target,key)}
   }):app
   const c=memoryProvider({revision:0,n:7},guarded)
   const r=c.review([{i:0},{i:1},{i:2}],'score','max')
   assert.deepEqual(observed,[[7,0],[7,1],[7,2]]);assert.equal(r.winner,2);assert.deepEqual(c.state(),{revision:0,n:7});assert.equal(probes,0);c.close()
 }
 for(const x of apps){
   const samples=[]
   for(let rep=0;rep<(counts?1:7);rep++)for(const enabled of rep%2?[true,false]:[false,true])samples.push(await sample(x,enabled,rep))
   assert.equal(new Set(samples.map(y=>y.pin)).size,1);assert.equal(new Set(samples.map(y=>y.quotesHash)).size,1)
   if(counts){const [a,b]=samples;assert.equal(a.digests,63);assert.equal(b.digests,1);assert.equal(a.cloneCount-b.cloneCount,63)}
   all.push(...samples)
 }
 if(!counts){
   for(const x of apps)for(const enabled of [false,true]){
     on(enabled);const h=open(x,x.name==='inventory');let s
     try{
       s=await h.start(h.store,{create:true});const owner=s.owner
       const initial=await s.compare(x.plan,{worker:true});sameOracle(x,initial,await s.evidence(initial.id))
       const oldJournal=structuredClone(h.current()._janus)
       h.driftAfterSnapshot();await assert.rejects(s.compare(x.plan,{reuse:false}),/state changed, recompare/)
       assert.deepEqual(h.current()._janus,oldJournal)
       h.conflict();await assert.rejects(s.compare(x.plan,{reuse:false}),/document changed/)
       assert.deepEqual(h.current()._janus,oldJournal)
       const r=await s.compare(x.plan),before=await s.state(),idx=expected(x).winner
       const adoptKey='selected';
       if(x.name==='inventory'){
         h.lose();await assert.rejects(s.approve(r.id,idx,adoptKey),/outcome uncertain/)
         s.close();s=await h.start(h.store,{owner})
       }else await s.approve(r.id,idx,adoptKey)
       const adoption=await s.recover(r.id,'adopt',adoptKey)
       assert.deepEqual(adoption.state,{...before,[x.plan.write]:expected(x).variants[idx].draft,revision:before.revision+1})
       const undo=await s.undo(r.id,'reverse',adoptKey)
       assert.deepEqual(undo.state,{...before,revision:before.revision+2})
       assert.equal(undo.parent,adoption.id);assert.deepEqual(await s.recover(r.id,'undo','reverse'),undo)
       assert.deepEqual(await s.state(),undo.state)
     }finally{s?.close();h.close()}
     // Also actual memory controller, to qualify the independent sync path.
     const m=memorySession(x.initial);try{const r=await m.compare(x.plan);sameOracle(x,r,m.evidence(r.id))}finally{m.close()}
   }
 }
 const median=xs=>{const y=[...xs].sort((a,b)=>a-b);return y[Math.floor(y.length/2)]}
 const summaries=apps.map(x=>({name:x.name,variants:[false,true].map(enabled=>{const list=all.filter(v=>v.name===x.name&&v.enabled===enabled);return {enabled,wallMs:median(list.map(v=>v.wallMs)),cpuMs:median(list.map(v=>v.cpuMs)),digests:counts?list[0].digests:undefined,clones:counts?list[0].cloneCount:undefined}})}))
 console.log(JSON.stringify({instrumented:counts,samples:all,summaries,pass:true}))
}finally{if(oldEnv===undefined)delete process.env[setting];else process.env[setting]=oldEnv;globalThis.structuredClone=originalClone;delete globalThis.__quoteBatchDigest;rmSync(tmp,{recursive:true,force:true})}

import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve,dirname} from 'node:path'
import {pathToFileURL,fileURLToPath} from 'node:url'
import {apps} from './compose-preview-changes-fixtures.mjs'
const sdk=resolve(process.argv[2]||join(dirname(fileURLToPath(import.meta.url)),'../sdk'))
const {documentSession,asyncDocumentSession,memorySession}=await import(pathToFileURL(join(sdk,'janus_compose.mjs')))
const {sqliteDocumentStore}=await import(pathToFileURL(join(sdk,'janus_sqlite_document.mjs')))
const tmp=mkdtempSync(join(tmpdir(),'janus-preview-changes-'))
// Independent canonical byte oracle (not the imported SDK implementation).
function ordered(v){if(Array.isArray(v))return v.map(ordered);if(v!==null&&typeof v==='object'){const o={};for(const k of Object.keys(v).sort())Object.defineProperty(o,k,{value:ordered(v[k]),enumerable:true});return o}return v}
const encoded=v=>JSON.stringify(ordered(v))
const hash=s=>createHash('sha256').update(s).digest('hex')
const digest=v=>hash(encoded(v))
const bytes=v=>Buffer.byteLength(encoded(v))
const V=v=>({kind:'value',bytes:bytes(v),sha256:digest(v),value:v})
const absent={kind:'absent'}
const row=x=>({path:x.path,kind:x.kind,before:Object.hasOwn(x,'before')?V(x.before):absent,after:Object.hasOwn(x,'after')?V(x.after):absent})
const frozen={supplier:'74edb380733617bd14752d1c17a4e365d33eb6fe7970f395e75224e3909f082a',maintenance:'56f7c4b70d0ac0c88bdba6d8b99da63b39df38086c1766c8cd90d5722e443546'}
function reconstruct(before,changes){
 let result=structuredClone(before)
 for(const c of changes){
   assert(c.path!==null&&c.before.kind!=='summary'&&c.after.kind!=='summary')
   if(c.path===''){assert.equal(c.kind,'replace');result=structuredClone(c.after.value);continue}
   const parts=c.path.slice(1).split('/').map(k=>k.replaceAll('~1','/').replaceAll('~0','~'))
   const key=parts.pop();let parent=result;for(const k of parts)parent=parent[k]
   if(c.before.kind==='absent')assert(!Object.hasOwn(parent,key));else assert.deepEqual(parent[key],c.before.value)
   if(c.after.kind==='absent')delete parent[key];else Object.defineProperty(parent,key,{value:structuredClone(c.after.value),enumerable:true,writable:true,configurable:true})
 }
 return result
}
const report=[]
try{
 for(const x of apps){
  assert.equal(hash(JSON.stringify(x.expected)),frozen[x.name])
  const file=join(tmp,x.name+'.db'),db=new DatabaseSync(file),peer=new DatabaseSync(file)
  db.exec("CREATE TABLE docs(id TEXT PRIMARY KEY,body TEXT NOT NULL);CREATE TABLE unrelated(v TEXT);INSERT INTO unrelated VALUES('keep')")
  db.prepare('INSERT INTO docs VALUES(?,?)').run('app',JSON.stringify(x.initial))
  const base=sqliteDocumentStore(db,{table:'docs',id:'app'}),asyncMode=x.name==='maintenance'
  let reads=0,writes=0,lost=false
  const read=()=>{reads++;return base.read()},commit=(p,n)=>{writes++;const ok=base.commit(p,n);if(ok&&lost){lost=false;throw Error('committed reply lost')}return ok}
  const store=asyncMode?{read:async()=>read(),commit:async(p,n)=>commit(p,n)}:{read,commit}
  const start=asyncMode?asyncDocumentSession:documentSession
  const current=()=>JSON.parse(peer.prepare("SELECT body FROM docs WHERE id='app'").get().body)
  let s=await start(store,{create:true})
  try{
   const owner=s.owner,r=await s.compare(x.plan),old=x.initial[x.plan.write],after=x.plan.drafts.selected
   const beforeReads=reads,beforeWrites=writes,p=await s.previewChanges(r.id,1)
   assert.equal(reads-beforeReads,1);assert.equal(writes,beforeWrites)
   assert.deepEqual(p,{scope:'archived',id:r.id,pin:r.pin,index:1,strategy:'selected',eligible:true,status:'prepared',revision:0,write:x.plan.write,beforeDigest:digest(old),afterDigest:digest(after),changes:x.expected.map(row),changesTruncated:false,summarizedValues:0,summarizedPaths:0,complete:true})
   assert.deepEqual(reconstruct(old,p.changes),after)
   const short=await s.previewChanges(r.id,1,{maxChanges:1})
   assert.deepEqual(short.changes,p.changes.slice(0,1));assert(short.changesTruncated&&!short.complete)
   const hidden=await s.previewChanges(r.id,1,{maxValueBytes:0})
   assert(!hidden.complete&&!hidden.changesTruncated&&hidden.summarizedValues>0)
   assert(hidden.changes.every(c=>['summary','absent'].includes(c.before.kind)&&['summary','absent'].includes(c.after.kind)))
   const wide=await s.previewChanges(r.id,2,{maxChanges:128,maxValueBytes:16})
   const large=wide.changes.find(c=>c.path===x.largeValuePath)
   assert.deepEqual(large.after,{kind:'summary',bytes:bytes(x.largeValue),sha256:digest(x.largeValue)})
   if(x.largePath){const long=wide.changes.find(c=>c.path===null);assert.equal(wide.summarizedPaths,1);assert.equal(long.pathBytes,Buffer.byteLength(x.largePath));assert.equal(long.pathSha256,hash(x.largePath))}
   if(x.changedLengthPath){const c=wide.changes.find(c=>c.path===x.changedLengthPath);assert.equal(c.kind,'replace');assert.equal(c.before.sha256,digest(old.queue));assert.equal(c.after.sha256,digest(x.plan.drafts.large.queue));assert(!wide.changes.some(c=>c.path?.startsWith(x.changedLengthPath+'/')))}
   assert.equal(wide.changesTruncated,false);assert.equal(wide.complete,false)
   const zero=await s.previewChanges(r.id,0);assert(zero.complete&&!zero.changes.length&&zero.beforeDigest===zero.afterDigest)
   for(const options of [null,{maxChanges:0},{maxChanges:129},{maxValueBytes:-1},{maxValueBytes:1025},{maxChanges:1.5},{typo:true}]){
      await assert.rejects(Promise.resolve().then(()=>s.previewChanges(r.id,1,options)),/preview options|maxChanges|maxValueBytes/)
   }
   for(const idx of [-1,3,1.5,'1'])await assert.rejects(Promise.resolve().then(()=>s.previewChanges(r.id,idx)),/alternative index/)
   await assert.rejects(Promise.resolve().then(()=>s.previewChanges('0'.repeat(64),1)),/unknown or damaged/)
   assert.equal(writes,beforeWrites)
   // Raw output size and elapsed/CPU, not wire transfer or guaranteed latency.
   const samples=[]
   for(let i=0;i<9;i++)for(const kind of i%2?['preview','evidence']:['evidence','preview']){
      const c0=process.cpuUsage(),t=performance.now(),r0=reads,w0=writes
      const result=kind==='preview'?await s.previewChanges(r.id,1):await s.evidence(r.id)
      const wallMs=performance.now()-t,c=process.cpuUsage(c0)
      assert.equal(reads-r0,1);assert.equal(writes,w0)
      samples.push({kind,rep:i,wallMs,cpuMs:(c.user+c.system)/1000,responseBytes:Buffer.byteLength(JSON.stringify(result))})
   }
   // Ordinary same-revision external write; archived preview remains identical.
   const raw=current();raw.external='ordinary writer';peer.prepare("UPDATE docs SET body=? WHERE id='app'").run(JSON.stringify(raw))
   assert.deepEqual(await s.previewChanges(r.id,1),p)
   await assert.rejects(Promise.resolve().then(()=>s.approve(r.id,1,'stale')),/review changed|state changed|recompare/)
   const fresh=await s.compare(x.plan),before=await s.state()
   const approval='chosen'
   if(asyncMode){lost=true;await assert.rejects(s.approve(fresh.id,1,approval),/outcome uncertain/);s.close();s=await start(store,{owner})}
   else await s.approve(fresh.id,1,approval)
   const a=await s.recover(fresh.id,'adopt',approval)
   assert.deepEqual(a.state,{...before,[x.plan.write]:after,revision:before.revision+1})
   assert.equal((await s.previewChanges(fresh.id,1)).status,'adopted')
   const u=await s.undo(fresh.id,'reversal',approval)
   assert.equal(u.parent,a.id);assert.deepEqual(await s.recover(fresh.id,'undo','reversal'),u)
   assert.deepEqual(u.state,{...before,revision:before.revision+2})
   assert.equal((await s.previewChanges(fresh.id,1)).status,'reversed')
   assert.equal(peer.prepare('SELECT v FROM unrelated').get().v,'keep')
   report.push({name:x.name,samples})
  }finally{s.close();peer.close();db.close()}
 }
 // Explicit count limit beyond 128; root array length mismatch is single change.
 const m=memorySession({revision:0,items:Array.from({length:140},()=>0)})
 try{
  const r=await m.compare({schema:'compose.json/1',write:'items',metric:'n',order:'max',score:'export default s=>({n:s.items.length})',drafts:{many:Array.from({length:140},()=>1),length:[0]}})
  const p=m.previewChanges(r.id,1,{maxChanges:128});assert.equal(p.changes.length,128);assert(p.changesTruncated&&!p.complete)
  const q=m.previewChanges(r.id,2,{maxValueBytes:0});assert.equal(q.changes.length,1);assert.equal(q.changes[0].path,'');assert.equal(q.changes[0].kind,'replace')
 }finally{m.close()}
 const median=xs=>{const a=[...xs].sort((a,b)=>a-b);return a[Math.floor(a.length/2)]}
 const summaries=report.map(x=>({name:x.name,variants:['evidence','preview'].map(kind=>{const a=x.samples.filter(v=>v.kind===kind);return{kind,responseBytes:a[0].responseBytes,wallMs:median(a.map(v=>v.wallMs)),cpuMs:median(a.map(v=>v.cpuMs))}})}))
 console.log(JSON.stringify({pass:true,report,summaries}))
}finally{rmSync(tmp,{recursive:true,force:true})}

// Actual Chromium IndexedDB application; no browser-side Node evaluation.
import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import {readFileSync as read,mkdtempSync,rmSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {tmpdir} from 'node:os'
import {createRequire} from 'node:module'
import {asyncDocumentSession} from '../sdk/janus_compose.mjs'
import {storageRequest,storageReply,storageTransport} from '../sdk/janus_storage_wire.mjs'
const [playwright,binary]=process.argv.slice(2),{chromium}=createRequire(import.meta.url)(resolve(playwright))
const root=resolve(import.meta.dirname,'..'),sdk=process.env.JANUS_BROWSER_SDK_DIR||join(root,'sdk'),initial=JSON.parse(read(join(import.meta.dirname,'browser-storage-fixture/initial.json'))),drafts=JSON.parse(read(join(import.meta.dirname,'browser-storage-fixture/alternatives.json')))
const html='<!doctype html><meta charset="utf-8"><title>Offline workshop</title>'
const server=createServer((req,res)=>{
 const u=new URL(req.url,'http://127.0.0.1')
 if(u.pathname==='/'){res.writeHead(200,{'Content-Type':'text/html'}).end(html);return}
 if(/^\/sdk\/janus_(browser_storage|storage_frame)\.mjs$/.test(u.pathname)){res.writeHead(200,{'Content-Type':'text/javascript'}).end(read(join(sdk,u.pathname.split('/').at(-1))));return}
 res.writeHead(404).end()
})
await new Promise(r=>server.listen(0,'127.0.0.1',r));const origin='http://127.0.0.1:'+server.address().port
const profile=mkdtempSync(join(tmpdir(),'janus-indexeddb-'))
let ctx
async function launch(){
 ctx=await chromium.launchPersistentContext(profile,{executablePath:resolve(binary),headless:true,chromiumSandbox:true,args:['--disable-background-networking','--disable-breakpad']})
 await ctx.route('**/*',r=>r.request().url().startsWith(origin+'/')?r.continue():r.abort())
}
async function page(seed=null){
 const p=await ctx.newPage();await p.goto(origin)
 await p.evaluate(async seed=>{
  const {indexedDBDocumentStore,handleStorageFrame}=await import('/sdk/janus_browser_storage.mjs')
  const open=indexedDB.open('offline-workshop',1)
  open.onupgradeneeded=()=>{const db=open.result;db.createObjectStore('jobs',{keyPath:'id'}).createIndex('uniqueLabel','label',{unique:true});db.createObjectStore('preferences')}
  const db=await new Promise((res,rej)=>{open.onsuccess=()=>res(open.result);open.onerror=()=>rej(open.error)})
  globalThis.db=db;globalThis.storage=indexedDBDocumentStore(db,{store:'jobs',key:'workshop'});globalThis.preferences=indexedDBDocumentStore(db,{store:'preferences',key:'shared'})
  globalThis.actualFrame=async bytes=>Array.from(await handleStorageFrame(new Uint8Array(bytes),storage))
  globalThis.nativeRead=async(store,key)=>{const t=db.transaction(store),q=t.objectStore(store).get(key);return await new Promise((res,rej)=>{q.onsuccess=()=>res(q.result);q.onerror=()=>rej(q.error)})}
  globalThis.nativeWrite=async(store,value,key)=>{const t=db.transaction(store,'readwrite'),os=t.objectStore(store);if(key!==undefined)os.put(value,key);else os.put(value);await new Promise((res,rej)=>{t.oncomplete=res;t.onabort=()=>rej(t.error)})}
  if(seed){await nativeWrite('jobs',seed);await nativeWrite('jobs',{id:'unrelated',revision:0,label:'unchanged'});await nativeWrite('preferences',{revision:0,theme:'warm'},'shared')}
 },seed)
 return p
}
const frame=(p,req)=>p.evaluate(bytes=>actualFrame(bytes),Array.from(storageRequest(req))).then(b=>storageReply(Buffer.from(b)))
const score='export default s=>({served:s.orders.reduce((n,r)=>n+(r.station===null?0:r.minutes),0),overload:Object.entries(s.capacity).reduce((n,[k,v])=>n+Math.max(0,s.orders.filter(r=>r.station===k).reduce((m,r)=>m+r.minutes,0)-v),0)})'
const plan={schema:'compose.json/1',write:'orders',score,metric:'served',order:'max',maximum:{overload:0},drafts}
const oracle=orders=>{const used=Object.fromEntries(Object.keys(initial.capacity).map(k=>[k,0]));for(const r of orders)if(r.station!==null)used[r.station]+=r.minutes;return [Object.values(used).reduce((a,b)=>a+b,0),Object.entries(used).reduce((a,[k,v])=>a+Math.max(0,v-initial.capacity[k]),0)]}
try{
 await launch();let a=await page(initial),b=await page()
 const unrelated=await b.evaluate(()=>nativeRead('jobs','unrelated'))
 let race=false,lost=false,knownFalse=0
 const st=storageTransport(async req=>{
  if(req.op==='commit'&&race){race=false;await b.evaluate(async()=>{const d=await nativeRead('jobs','workshop');d.notes.version++;d.notes.lastEditor='second tab';await nativeWrite('jobs',d)})}
  const value=await frame(a,req)
  if(req.op==='commit'&&value===false)knownFalse++
  if(req.op==='commit'&&lost&&value===true){lost=false;throw Error('application reply lost after native transaction complete')}
  return value
 })
 let c=await asyncDocumentSession(st,{create:true});const owner=c.owner
 const r=await c.compare(plan);assert.equal(r.winner,2);assert.deepEqual(r.quotes.map(q=>[q.served,q.overload]),[oracle(initial.orders),...Object.values(drafts).map(oracle)])
 const before=await b.evaluate(()=>nativeRead('jobs','workshop'));assert.deepEqual(before.orders,initial.orders)
 race=true;await assert.rejects(c.approve(r.id,1,'stale'),/document changed/);assert.equal(knownFalse,1)
 const advanced=await b.evaluate(()=>nativeRead('jobs','workshop'));assert.equal(advanced.revision,initial.revision);assert.equal(advanced.notes.version,8);assert.deepEqual(advanced.orders,initial.orders)
 await assert.rejects(c.recover(r.id,'adopt','stale'),/no matching/)
 const fresh=await c.compare(plan);lost=true;await assert.rejects(c.approve(fresh.id,1,'lost'),/uncertain/)
 await assert.rejects(c.update(()=>{}),/uncertain/);c.close()
 const applied=await b.evaluate(()=>nativeRead('jobs','workshop'));assert.deepEqual(applied.orders,drafts.partial);assert.equal(applied.revision,4);assert.deepEqual(applied.notes,advanced.notes)
 // Both tabs and actual persistent Chromium profile close; reopen the database.
 await ctx.close();ctx=null;await launch();a=await page();b=await page()
 c=await asyncDocumentSession(storageTransport(req=>frame(a,req)),{owner})
 const receipt=await c.recover(fresh.id,'adopt','lost')
 assert.deepEqual(receipt.state.orders,drafts.partial)
 assert.deepEqual(receipt,applied._janus.reviews.find(x=>x.id===fresh.id).adopt)
 const undo=await c.undo(fresh.id,'reverse','lost');assert.equal(undo.parent,receipt.id);assert.deepEqual(undo.state.orders,initial.orders)
 const final=await b.evaluate(()=>nativeRead('jobs','workshop'))
 assert.deepEqual(final.orders,initial.orders);assert.equal(final.revision,5);assert.deepEqual(final.notes,advanced.notes)
 assert.deepEqual(await b.evaluate(()=>nativeRead('jobs','unrelated')),unrelated)
 assert.deepEqual(await c.recover(fresh.id,'undo','reverse'),undo);c.close()
 // An out-of-line key uses the same native atomic transaction, no record creation.
 const prefs=await a.evaluate(async()=>{const old=await preferences.read();const ok=await preferences.commit(old,{state:{revision:1,theme:'cool'},meta:{owner:'app-test'}});const stale=await preferences.commit(old,{state:{revision:2,theme:'wrong'},meta:{owner:'app-test'}});return {ok,stale,row:await nativeRead('preferences','shared')}})
 assert.deepEqual(prefs,{ok:true,stale:false,row:{revision:1,theme:'cool',_janus:{owner:'app-test'}}})
 const canceled=await a.evaluate(async()=>{
  // A cooperating application's global default-error handler may suppress
  // native abort. Unique index put now must explicitly abort and reject.
  let seen=0;db.onerror=e=>{seen++;e.preventDefault()}
  const prior=await storage.read(),before=await nativeRead('jobs','workshop')
  let rejected=false
  try{await storage.commit(prior,{state:{...prior.state,label:'unchanged'},meta:prior.meta})}catch{rejected=true}
  const after=await nativeRead('jobs','workshop');db.onerror=null
  return {rejected,seen,unchanged:JSON.stringify(before)===JSON.stringify(after)}
 })
 assert.deepEqual(canceled,{rejected:true,seen:1,unchanged:true})
 const controls=await a.evaluate(async()=>{
  const {indexedDBDocumentStore,handleStorageFrame}=await import('/sdk/janus_browser_storage.mjs')
  let failures=0,calls=0;const invalid=['{"op":"read","op":"commit","args":[]}\n','{"op":"commit","args":[{"state":{},"resource":-0},{"state":{},"meta":{}}]}\n']
  for(const x of invalid)try{await handleStorageFrame(new TextEncoder().encode(x),{read(){calls++},commit(){calls++}})}catch{failures++}
  const old=await storage.read();try{await storage.commit(old,{state:{...old.state,id:'different'},meta:old.meta})}catch{failures++}
  try{await indexedDBDocumentStore(db,{store:'jobs',key:'missing'}).read()}catch{failures++}
  return {failures,calls}
 })
 assert.deepEqual(controls,{failures:4,calls:0})
 console.log(JSON.stringify({actualChromium:true,twoTabs:true,persistentBrowserRestart:true,oracleQuotes:r.quotes.map(q=>[q.served,q.overload]),staleCAS:knownFalse,postCommitLost:true,originalReceiptRecovered:true,reverseParent:true,unrelatedRecordUnchanged:true,inlineAndOutOfLineKeys:true,canceledPutError:canceled,controls}))
}finally{await ctx?.close();await new Promise(r=>server.close(r));rmSync(profile,{recursive:true,force:true})}

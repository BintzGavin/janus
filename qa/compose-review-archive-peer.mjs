import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
const sdk=process.env.JANUS_TEST_SDK
const {asyncDocumentSession,sqliteJSONColumnStore,compactComposeReviews:compact,inspectArchivedReview:inspectOld,recoverArchivedReceipt:recover}=await import(sdk?pathToFileURL(join(sdk,'janus_compose.mjs')):new URL('../sdk/janus_compose.mjs',import.meta.url))
const [file,owner,id]=process.argv.slice(2),d=new DatabaseSync(file)
d.exec('PRAGMA synchronous=FULL;PRAGMA busy_timeout=5000')
const s=sqliteJSONColumnStore(d,{resource:'r',table:'jobs',keys:{id:'west'},column:'body'})
const archive={read(pin){const r=d.prepare('SELECT body FROM archive WHERE pin=?').get(pin);if(!r)throw Error('missing archive');return JSON.parse(r.body)},put(pin,chunk){d.prepare('INSERT OR IGNORE INTO archive VALUES(?,?)').run(pin,JSON.stringify(chunk));return true}}
const adopt=await recover(s,archive,{owner,review:id,action:'adopt',key:'chosen'}),undo=await recover(s,archive,{owner,review:id,action:'undo',key:'rev'})
assert.equal(undo.parent,adopt.id)
const c=await asyncDocumentSession(s,{owner})
try{
 assert.equal((await c.history()).length,2)
 const spec={schema:'compose.json/1',write:'stock',metric:'n',order:'max',score:'export default s=>({n:s.stock.reduce((a,b)=>a+b,0)})',drafts:{new:[1,1,1]}}
 const h1=await c.compare(spec);await c.compare(spec);const h3=await c.compare(spec);assert((await c.replay(h3.id)).matches)
 const before=await s.read();await assert.rejects(compact(s,{...archive,put:()=>false},{owner}),/did not confirm/);assert.deepEqual(await s.read(),before)
 let drifted=false;const stale=await compact(s,{read:archive.read,put(pin,chunk){const result=archive.put(pin,chunk);if(!drifted){drifted=true;d.prepare("UPDATE jobs SET body=? WHERE id='west'").run(JSON.stringify(before.state,null,2)+'\n')}return result}},{owner,retainLatest:1})
 assert.equal(stale.committed,false);assert.deepEqual((await s.read()).meta,before.meta);assert.deepEqual((await s.read()).state,before.state)
 const r=await compact(s,archive,{owner,retainLatest:1});assert(r.committed&&r.archived===4)
 const found=await inspectOld(s,archive,{owner,review:h1.id});assert.equal(found.pin,h1.pin);assert.equal(found.archived,true)
 assert.deepEqual(await recover(s,archive,{owner,review:id,action:'undo',key:'rev'}),undo)
 assert.deepEqual((await c.history()).map(x=>x.id),[h3.id]);assert.equal(d.prepare("SELECT body FROM jobs WHERE id='east'").get().body,'{"revision":9,"stock":[]}')
 console.log(JSON.stringify({adopt,undo,review:h1.id,pin:h1.pin,head:r.head}))
}finally{c.close();d.close()}

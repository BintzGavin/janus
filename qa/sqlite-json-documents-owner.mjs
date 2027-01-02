import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {execFileSync,spawnSync} from 'node:child_process'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {pathToFileURL,fileURLToPath} from 'node:url'
const sdk=process.env.JANUS_TEST_SDK
const {asyncDocumentSession,sqliteJSONDocumentProjectionStore}=await import(sdk?pathToFileURL(join(sdk,'janus_compose.mjs')):new URL('../sdk/janus_compose.mjs',import.meta.url))
const config={resource:'dispatch',group:'change',revision:{table:'revisions',keys:{site:'west'},column:'rev'},documents:{routes:{table:'policies',keys:{site:'west'},column:'routes'},limits:{table:'policies',keys:{site:'west'},column:'limits'}}}
const base={routes:{used:8},limits:{max:8}},safe={routes:{used:4},limits:{max:4}}
const plan={schema:'compose.json/1',write:'change',metric:'load',order:'min',score:'export default s=>({load:s.change.routes.used,invalid:Number(s.change.routes.used!==s.change.limits.max || s.change.routes.used<0)})',maximum:{invalid:0},drafts:{safe,bad:{routes:{used:-1},limits:{max:4}}}}
const open=file=>{const db=new DatabaseSync(file);db.exec('PRAGMA foreign_keys=ON; PRAGMA synchronous=FULL');return db}
if(process.argv[2]==='lose'){
 const [file,owner,id]=process.argv.slice(3),db=open(file),storage=sqliteJSONDocumentProjectionStore(db,config)
 const wrapped={read:()=>storage.read(),commit:async (prior,next)=>{const ok=await storage.commit(prior,next);if(ok)process.exit(91);return ok}}
 const c=await asyncDocumentSession(wrapped,{owner});await c.approve(id,1,'chosen');process.exit(92)
}
const tmp=mkdtempSync(join(tmpdir(),'janus-json-docs-'));let db,c
try{
 const file=join(tmp,'app.db');db=open(file);db.exec("CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;CREATE TABLE revisions(site TEXT PRIMARY KEY,rev INTEGER NOT NULL) STRICT; INSERT INTO revisions VALUES('west',0),('east',11);CREATE TABLE policies(site TEXT PRIMARY KEY,routes TEXT,limits TEXT,note TEXT,CHECK(json_extract(routes,'$.used')=json_extract(limits,'$.max'))) STRICT;INSERT INTO policies VALUES('west','{ \"used\": 8 }','{ \"max\":8 }','preserve'),('east','{\"used\":3}','{\"max\":3}','untouched')")
 const other=db.prepare("SELECT * FROM policies WHERE site='east'").get(),st=()=>sqliteJSONDocumentProjectionStore(db,config)
 c=await asyncDocumentSession(st(),{create:true});const owner=c.owner,h=await c.compare(plan);assert.equal(h.winner,1);assert.equal(h.quotes[1].eligible,true);c.close();c=null;db.close();db=null
 const r=spawnSync(process.execPath,[fileURLToPath(import.meta.url),'lose',file,owner,h.id],{env:process.env,encoding:'utf8'});assert.equal(r.status,91,r.stderr)
 db=open(file);assert.deepEqual((await st().read()).state,{revision:1,change:safe});c=await asyncDocumentSession(st(),{owner});const a=await c.recover(h.id,'adopt','chosen');assert.deepEqual(a.state.change,safe)
 const u=await c.undo(h.id,'reverse','chosen');assert.equal(u.parent,a.id);assert.deepEqual(u.state,{revision:2,change:base});assert.deepEqual(await c.recover(h.id,'undo','reverse'),u)
 const h2=await c.compare(plan);db.prepare("UPDATE policies SET routes=?,limits=? WHERE site='west'").run('{ "used" : 7 }','{ "max":7 }')
 // A competing application change without a revision bump must refuse the saved review.
 const before=await st().read();await assert.rejects(c.approve(h2.id,1,'obsolete'),/changed|stale|review/i)
 assert.deepEqual(db.prepare("SELECT * FROM policies WHERE site='east'").get(),other);assert.equal(db.prepare("SELECT note FROM policies WHERE site='west'").get().note,'preserve');assert.deepEqual(await st().read(),before)
 console.log('actual file-backed owner: Node review, process exit91 after commit, exact recover and reverse, unrelated row intact')
}finally{try{c?.close()}catch{};try{db?.close()}catch{};rmSync(tmp,{recursive:true,force:true})}

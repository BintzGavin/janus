import assert from 'node:assert/strict'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {DatabaseSync} from 'node:sqlite'
import {spawnSync} from 'node:child_process'
import {bindSqliteDocument,documentProvider} from '../sdk/janus.mjs'
import {sqliteDocumentStore} from '../sdk/janus_sqlite_document.mjs'
const dir=mkdtempSync(join(tmpdir(),'janus-sqlite-doc-')),file=join(dir,'warehouse.db')
const a=new DatabaseSync(file),b=new DatabaseSync(file)
const body=(stock=10)=>JSON.stringify({revision:0,stock,notes:'café'})
const opts={table:'documents',id:'warehouse-A',contract:'inventory/1'}
const app={
 view:s=>({revision:s.revision,stock:s.stock,notes:s.notes}),
 quote:(s,x)=>({ok:Number.isSafeInteger(x.units)&&x.units>0&&x.units<=s.stock,ship:x.units,remaining:s.stock-x.units}),
 apply:(s,x)=>{s.previous=s.stock;s.stock-=x.units;s.revision++},
 undo:s=>{s.stock=s.previous;delete s.previous;s.revision++}
}
const read=(db,id='warehouse-A')=>db.prepare('SELECT body FROM documents WHERE id=?').get(id).body
const json=(db,id)=>JSON.parse(read(db,id))
const put=(db,id,value)=>db.prepare('UPDATE documents SET body=? WHERE id=?').run(value,id)
const others=()=>[read(a,'warehouse-B'),a.prepare('SELECT * FROM orders ORDER BY id').all()]
try{
 a.exec('PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE documents(id TEXT PRIMARY KEY,body TEXT NOT NULL); CREATE TABLE orders(id INTEGER PRIMARY KEY,status TEXT); INSERT INTO orders VALUES(1,\'pending\')')
 const insert=a.prepare('INSERT INTO documents VALUES(?,?)')
 insert.run('warehouse-A',body());insert.run('warehouse-B',body(90))
 const untouched=others()
 // Ordinary application passes its existing connection; Janus only owns one row.
 let s=await bindSqliteDocument(a,app,{...opts,create:true})
 const owner=s.owner
 assert.deepEqual(s.state(),{revision:0,stock:10,notes:'café'})
 const review=s.review([{units:2},{units:7},{units:12}],'ship','max')
 assert.equal(review.winner,1)
 assert.deepEqual(s.state(),{revision:0,stock:10,notes:'café'})
 assert.deepEqual(others(),untouched)
 const selected=s.approveKeyed(review.id,1,'dispatch-001')
 assert.equal(selected.status,'adopted')
 const receipt=s.inspect(review.id).adopt
 assert.deepEqual(receipt.state,{revision:1,stock:3,notes:'café'})
 assert.deepEqual(others(),untouched)
 s.close();assert.equal(a.prepare('SELECT 42 n').get().n,42)
 // Use separate existing connection to recover exact original receipt.
 s=await bindSqliteDocument(b,app,opts)
 assert.equal(s.owner,owner)
 const repeat=s.approveKeyed(review.id,1,'dispatch-001')
 assert.equal(repeat.receipt,selected.receipt)
 assert.deepEqual(s.inspect(review.id).adopt,receipt)
 assert.throws(()=>s.approveKeyed(review.id,1,'different'),/already decided/)
 assert.equal(s.undoKeyed(review.id,'undo-001','dispatch-001').status,'reversed')
 assert.deepEqual(s.state(),{revision:2,stock:10,notes:'café'})
 s.close()
 // Separate row's independently enrolled identity and state remain independent.
 const other=await bindSqliteDocument(b,app,{...opts,id:'warehouse-B',create:true})
 assert.notEqual(other.owner,owner);assert.equal(other.state().stock,90);other.close()
 assert.equal(json(a).stock,10)
 // A separate process commits, then terminates without delivering a reply.
 insert.run('warehouse-crash',body(18))
 const crashOpts={...opts,id:'warehouse-crash'}
 let crash=await bindSqliteDocument(a,app,{...crashOpts,create:true})
 const crashReview=crash.review([{units:5},{units:8}],'ship','max')
 const crashOwner=crash.owner;crash.close()
 const sdk=new URL('../sdk/janus.mjs',import.meta.url).href
 const child=spawnSync(process.execPath,['--input-type=module','-e',`
  import {DatabaseSync} from 'node:sqlite';import {bindSqliteDocument} from ${JSON.stringify(sdk)};
  const db=new DatabaseSync(process.argv[1]);
  const app={view:${app.view.toString()},quote:${app.quote.toString()},apply:${app.apply.toString()},undo:${app.undo.toString()}};
  const s=await bindSqliteDocument(db,app,${JSON.stringify(crashOpts)});
  s.approveKeyed(process.argv[2],1,'lost-reply');
  process.exit(17);
 `,file,crashReview.id],{encoding:'utf8'})
 assert.equal(child.status,17,child.stderr);assert.equal(child.stdout,'')
 crash=await bindSqliteDocument(b,app,crashOpts)
 assert.equal(crash.owner,crashOwner)
 const lost=crash.inspect(crashReview.id)
 assert.equal(lost.requests.adopt,'lost-reply');assert.equal(lost.adopt.state.stock,10);assert.equal(lost.adopt.state.revision,1)
 assert.equal(crash.approveKeyed(crashReview.id,1,'lost-reply').receipt,lost.adopt.id)
 assert.equal(crash.state().revision,1);crash.close()
 // A genuine same-revision concurrent edit between snapshot and CAS.
 const storage=sqliteDocumentStore(a,opts),old=storage.read()
 const edited={...json(b),notes:'capital changed'};put(b,opts.id,JSON.stringify(edited))
 assert.equal(storage.commit(old,{state:{...old.state,stock:0},meta:old.meta}),false)
 assert.equal(json(a).stock,10);assert.equal(json(a).notes,'capital changed')
 // The higher-level provider does not retry a failed review commit.
 let injected=0
 const wrapped={read:storage.read,commit(prior,next){
  injected++;put(b,opts.id,JSON.stringify({...json(b),notes:'another writer'}))
  return storage.commit(prior,next)
 }}
 s=documentProvider(wrapped,app,{contract:opts.contract})
 const history=s.history()
 assert.throws(()=>s.review([{units:1}],'ship','max'),/document changed/)
 assert.equal(injected,1);assert.deepEqual(s.history(),history)
 assert.equal(s.state().notes,'another writer');assert.equal(s.state().revision,2)
 s.close()
 // Caller-initiated transactions are never silently committed or rolled back.
 a.exec('BEGIN');assert.throws(()=>storage.read(),/idle/);assert.equal(a.isTransaction,true);a.exec('ROLLBACK')
 // Enrolled rows are exact existing application data, not silent schema creation.
 assert.throws(()=>sqliteDocumentStore(a,{table:'documents; DROP TABLE orders',id:opts.id}),/invalid document table/)
 assert.throws(()=>sqliteDocumentStore(a,{table:'documents',id:'missing'}).read(),/exactly one/)
 await assert.rejects(()=>bindSqliteDocument(a,app,{...opts,create:true}),/already enabled/)
 await assert.rejects(()=>bindSqliteDocument(a,app,{...opts,contract:'wrong-contract'}),/wrong document owner/)
 // A trigger that changes the saved body is rejected and completely rolled back.
 const before=read(a)
 a.exec("CREATE TRIGGER rewritten AFTER UPDATE OF body ON documents WHEN NEW.id='warehouse-A' BEGIN UPDATE documents SET body='{}' WHERE id=NEW.id; END")
 const snap=storage.read()
 assert.throws(()=>storage.commit(snap,{state:{...snap.state,stock:4},meta:snap.meta}),/changed unexpectedly/)
 assert.equal(read(a),before)
 assert.deepEqual(a.prepare('SELECT * FROM orders ORDER BY id').all(),untouched[1])
 assert.equal(a.isTransaction,false)
 a.exec("DROP TRIGGER rewritten; CREATE TRIGGER side_effect AFTER UPDATE OF body ON documents WHEN NEW.id='warehouse-A' BEGIN UPDATE orders SET status='changed' WHERE id=1; END")
 const effect=storage.read()
 assert.throws(()=>storage.commit(effect,{state:{...effect.state,stock:7},meta:effect.meta}),/changed other SQLite rows/)
 assert.equal(read(a),before);assert.deepEqual(others()[1],untouched[1]);assert.equal(a.isTransaction,false)
 s=await bindSqliteDocument(a,app,opts)
 assert.throws(()=>s.review([{units:1}],'ship','max'),/changed other SQLite rows/)
 assert.equal(read(a),before);assert.deepEqual(others()[1],untouched[1]);s.close()
 // SQLite total_changes omits auxiliary REPLACE deletes. Override the table's
 // default conflict action so a body collision cannot delete another row.
 a.exec('CREATE TABLE collision(id TEXT PRIMARY KEY,body TEXT UNIQUE ON CONFLICT REPLACE)')
 const ci=a.prepare('INSERT INTO collision VALUES(?,?)'),get=a.prepare('SELECT body FROM collision WHERE id=?')
 ci.run('a',body());s=await bindSqliteDocument(a,app,{table:'collision',id:'a',contract:'inventory/1',create:true})
 const original=get.get('a').body,target=JSON.parse(original)
 target.revision++;target._janus.serial++
 const otherBody=JSON.stringify(target);ci.run('b',otherBody)
 assert.throws(()=>s.update(d=>{d.revision++}),/UNIQUE constraint failed/)
 assert.equal(get.get('a').body,original);assert.equal(get.get('b').body,otherBody);assert.equal(a.isTransaction,false);s.close()
 console.log('Existing real SQLite document row: independent owner, unchanged other rows, exact adopt/reopen/recover/reverse, real child exit after commit, same-revision CAS conflict, once-only failure, caller transaction isolation, trigger rollback PASS')
}finally{a.close();b.close();rmSync(dir,{recursive:true,force:true})}

import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import assert from 'node:assert/strict'
import {DecisionJournal} from '../sdk/janus_intents.mjs'
const root=mkdtempSync(join(tmpdir(),'janus-intent-controls-'))
const mem=new DatabaseSync(':memory:')
try{assert.throws(()=>new DecisionJournal(mem,{create:true}),/file-backed/)}finally{mem.close()}
const db=new DatabaseSync(join(root,'journal.db'))
try{
 db.exec('PRAGMA synchronous=FULL')
 const j=new DecisionJournal(db,{create:true})
 const target={schema:'janus.target/1',owner:'synthetic-桜',project:join(root,'project')}
 const review='a'.repeat(64)
 for(const bad of [-1,256,0.5,'0',NaN])assert.throws(()=>j.recordAdoption(target,review,bad),/invalid selected index/)
 for(const bad of ['', 'x'.repeat(129),'é',null,1])assert.throws(()=>j.recordAdoption(target,review,0,{key:bad}),/invalid request key/)
 for(const bad of [target.project,{schema:'janus.target/1',owner:target.owner,socket:join(root,'socket')},{...target,project:'relative'},{...target,owner:''},{...target,extra:true}])assert.throws(()=>j.recordAdoption(bad,review,0),/pinned registered-project/)
 assert.throws(()=>j.recordAdoption(target,'a'.repeat(63),0),/review identity/)
 const staged=j.recordAdoption(target,review,1,{key:'explicit'})
 assert.equal(staged.phase,'staged');assert.deepEqual(j.list(),[staged])
 assert.throws(()=>j.recordAdoption(target,review,1,{key:'different'}),/UNIQUE/)
 assert.throws(()=>j.recordUndo(staged.id),/confirmed adoption/)
 await assert.rejects(j.reconcile(staged.id),/not dispatched/)
 db.exec('BEGIN')
 try{assert.throws(()=>j.get(staged.id),/idle SQLite/)}finally{db.exec('ROLLBACK')}
 db.exec('PRAGMA synchronous=OFF')
 assert.throws(()=>j.get(staged.id),/durable journal/)
 db.exec('PRAGMA synchronous=FULL')
 assert.deepEqual(j.get(staged.id),staged)
 console.log('Node source negative controls PASS; explicit Unicode target, no provider access')
}finally{db.close();rmSync(root,{recursive:true,force:true})}

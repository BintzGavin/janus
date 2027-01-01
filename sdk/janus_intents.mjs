// Explicit application-owned durable decision intents, shared with the Python SDK.
import {DatabaseSync} from 'node:sqlite';
import {randomUUID} from 'node:crypto';
import {isAbsolute} from 'node:path';
import {client} from './janus.mjs';
import {raw,check,num,record} from './jh1.mjs';
const C=`CREATE TABLE janus_client_intents(
 id TEXT PRIMARY KEY NOT NULL,
 owner TEXT NOT NULL,
 review_id TEXT NOT NULL,
 action TEXT NOT NULL CHECK(action IN ('adopt','undo')),
 request_key TEXT NOT NULL,
 phase TEXT NOT NULL CHECK(phase IN ('staged','uncertain','confirmed')),
 target_json TEXT NOT NULL,
 choice_index INTEGER,
 parent_key TEXT,
 parent_receipt TEXT,
 receipt_json TEXT,
 UNIQUE(owner,review_id,action),
 UNIQUE(owner,request_key),
 CHECK((action='adopt' AND choice_index IS NOT NULL AND parent_key IS NULL AND parent_receipt IS NULL) OR
       (action='undo' AND choice_index IS NULL AND parent_key IS NOT NULL AND parent_receipt IS NOT NULL)),
 CHECK((phase='confirmed' AND receipt_json IS NOT NULL) OR (phase!='confirmed' AND receipt_json IS NULL))
)`;
const fields='id,owner,review_id,action,request_key,phase,target_json,choice_index,parent_key,parent_receipt,receipt_json';
const fresh=()=>randomUUID().replaceAll('-','');
const same=(a,b)=>raw(a)===raw(b);
function targetOf(t){check(record(t)&&Object.keys(t).sort().join(',')==='owner,project,schema'&&t.schema==='janus.target/1'&&typeof t.owner==='string'&&t.owner.length&&!t.owner.includes('\0')&&typeof t.project==='string'&&isAbsolute(t.project)&&!t.project.includes('\0'),'expected pinned registered-project target');return JSON.parse(raw(t));}
function keyOf(k){if(k===undefined)k=fresh();check(typeof k==='string'&&k.length>=1&&k.length<=128&&!/[^\x00-\x7f]/.test(k),'invalid request key');return k;}
function decode(r){check(r,'unknown intent');return {id:r.id,owner:r.owner,review_id:r.review_id,action:r.action,key:r.request_key,phase:r.phase,target:JSON.parse(r.target_json),index:r.choice_index,parent_key:r.parent_key,parent_receipt:r.parent_receipt,receipt:r.receipt_json===null?null:JSON.parse(r.receipt_json)};}
export class DecisionJournal {
 #db;
 constructor(db,{create=false}={}){this.#db=db;check(typeof create==='boolean','explicit create flag required');this.#ready();if(create)this.#write(()=>db.exec(C),true);this.#schema();}
 #ready(){const db=this.#db;check(db instanceof DatabaseSync&&db.isOpen&&!db.isTransaction,'journal requires idle SQLite connection');check(db.prepare('PRAGMA database_list').all().some(r=>r.name==='main'&&r.file),'journal requires file-backed SQLite');check(db.prepare('PRAGMA main.synchronous').get().synchronous>=2&&!['off','memory'].includes(db.prepare('PRAGMA main.journal_mode').get().journal_mode.toLowerCase()),'journal requires synchronous FULL/EXTRA and durable journal mode');}
 #schema(){const db=this.#db;check(db.prepare('SELECT sql FROM main.sqlite_schema WHERE type=? AND name=?').get('table','janus_client_intents')?.sql===C,'missing or incompatible decision intent journal');for(const schema of ['main','temp'])check(!db.prepare('SELECT 1 FROM '+schema+'.sqlite_schema WHERE type=? AND tbl_name=?').get('trigger','janus_client_intents'),'decision intent journal must have no triggers');}
 #write(fn,creating=false){this.#ready();const db=this.#db;db.exec('BEGIN IMMEDIATE');try{if(!creating)this.#schema();const result=fn();if(creating)this.#schema();db.exec('COMMIT');return result;}catch(e){if(db.isTransaction)db.exec('ROLLBACK');throw e;}}
 #get(id){return decode(this.#db.prepare('SELECT '+fields+' FROM main.janus_client_intents WHERE id=?').get(id));}
 get(id){this.#ready();return this.#get(id);}
 list(){this.#ready();return this.#db.prepare('SELECT '+fields+' FROM main.janus_client_intents ORDER BY rowid').all().map(decode);}
 #record(target,review,action,key,index,parent,parentReceipt){check(typeof review==='string'&&/^[0-9a-f]{64}$/.test(review)&&review.length===64,'invalid review identity');key=keyOf(key);const id=fresh();this.#write(()=>this.#db.prepare('INSERT INTO main.janus_client_intents ('+fields+') VALUES(?,?,?,?,?,?,?,?,?,?,?)').run(id,target.owner,review,action,key,'staged',raw(target),index,parent,parentReceipt,null));return this.get(id);}
 recordAdoption(target,review,index,{key}={}){check(Number.isInteger(index)&&index>=0&&index<256,'invalid selected index');return this.#record(targetOf(target),review,'adopt',key,index,null,null);}
 recordUndo(id,{key}={}){const a=this.get(id);check(a.phase==='confirmed'&&a.action==='adopt','undo needs confirmed adoption intent');return this.#record(a.target,a.review_id,'undo',key,null,a.key,a.receipt.id);}
 #claim(id){const before=this.#write(()=>{const a=this.#get(id);check(a.phase==='staged','intent already claimed; reconcile, never redispatch');check(Number(this.#db.prepare("UPDATE main.janus_client_intents SET phase='uncertain' WHERE id=? AND phase='staged'").run(id).changes)===1,'intent already claimed');return a;});const a=this.get(id);check(same(a,{...before,phase:'uncertain'}),'intent changed after claim; no dispatch');return a;}
 async #receipt(a,c){check(c.owner===a.owner,'different application owner');const receipt=await c.recover(a.review_id,a.action,a.key),h=await c.inspect(a.review_id);check(h.owner===a.owner&&h.id===a.review_id&&h.requests?.[a.action]===a.key&&same(h[a.action],receipt),'unconfirmed receipt identity');check(record(receipt)&&['id','key','base','state','input','quote','parent'].every(k=>Object.hasOwn(receipt,k))&&typeof receipt.id==='string'&&receipt.id&&num(receipt.base)&&receipt.key===(a.action==='adopt'?'ha':'hu')+a.review_id.slice(0,30)&&record(receipt.state),'invalid confirmed receipt shape');if(a.action==='adopt')check(['adopted','reversed'].includes(h.status)&&h.index===a.index&&receipt.parent===null&&record(receipt.input)&&record(receipt.quote),'different selected adoption');else check(h.status==='reversed'&&h.requests?.adopt===a.parent_key&&h.adopt?.id===a.parent_receipt&&receipt.parent===a.parent_receipt&&receipt.input===null&&receipt.quote===null,'different reversal parent');return receipt;}
 #confirm(a,receipt){this.#write(()=>{const now=this.#get(a.id);check(['owner','review_id','action','key','target','index','parent_key','parent_receipt'].every(k=>same(now[k],a[k])),'intent changed');if(now.phase==='confirmed')check(same(now.receipt,receipt),'conflicting confirmed receipt');else{check(now.phase==='uncertain','intent not claimed');check(Number(this.#db.prepare("UPDATE main.janus_client_intents SET phase='confirmed',receipt_json=? WHERE id=? AND phase='uncertain'").run(raw(receipt),a.id).changes)===1,'intent changed');}});return this.get(a.id);}
 async dispatch(id){const a=this.#claim(id),c=await client(a.target);let receipt;try{check(c.owner===a.owner,'different application owner');if(a.action==='adopt')await c.approveKeyed(a.review_id,a.index,a.key);else await c.undoKeyed(a.review_id,a.key,a.parent_key);receipt=await this.#receipt(a,c);}finally{await c.close();}return this.#confirm(a,receipt);}
 async reconcile(id){const a=this.get(id);if(a.phase==='confirmed')return a;check(a.phase==='uncertain','intent not dispatched');const c=await client(a.target);let receipt;try{receipt=await this.#receipt(a,c);}finally{await c.close();}return this.#confirm(a,receipt);}
}

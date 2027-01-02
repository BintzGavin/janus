// Explicit application-owned durable decision intents, shared with the Python SDK.
import {DatabaseSync} from 'node:sqlite';
import {randomUUID} from 'node:crypto';
import {isAbsolute} from 'node:path';
import {client} from './janus.mjs';
import {raw,check,num,record} from './jh1.mjs';
import {digest,offers,project} from './compose_engine.mjs';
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
const COMPOSE='janus.compose-intent/1',REGISTERED='janus.target/1';
function resourceOf(r){check(typeof r==='string'&&r.length>=1&&r.length<=256&&!/[^\x20-\x7e]/.test(r)&&r.trim()===r,'expected stable application resource ID');return r;}
function composeInputs(bundle,pin){return bundle.variants.map((_,index)=>({pin,index,...(index===0?{bundle}:{})}));}
function composeEvidence(h,owner,review,pin,index=null){
 check(record(h)&&h.owner===owner&&h.id===review&&h.pin===pin&&typeof pin==='string'&&/^[0-9a-f]{64}$/.test(pin)&&pin.length===64&&digest(h.bundle)===pin,'different Compose review evidence');
 const b=h.bundle,spec=b.spec,quotes=offers(b);
 check(spec.schema==='compose.json/1'&&['min','max'].includes(spec.order)&&h.metric===spec.metric&&h.order===spec.order&&digest(h.quotes)===digest(quotes)&&digest(h.before)===digest(spec.base)&&h.revision===spec.base.revision,'different Compose review display');
 check(digest(h.inputs)===digest(composeInputs(b,pin)),'different Compose input alternatives');
 if(h.status==='prepared')check(h.index===null&&h.receipt===null&&!h.adopt&&!h.undo&&(!h.requests||Object.keys(h.requests).length===0),'invalid prepared Compose evidence');
 let winner=null;for(let i=0;i<quotes.length;i++)if(quotes[i].eligible&&(winner===null||(spec.order==='min'?quotes[i][spec.metric]<quotes[winner][spec.metric]:quotes[i][spec.metric]>quotes[winner][spec.metric])))winner=i;
 check(h.winner===winner&&(index===null||Number.isInteger(index)&&quotes[index]?.eligible===true),'different Compose winner or ineligible choice');
 return b;
}
function composeTarget(resource,h,index){
 check(record(h)&&h.status==='prepared'&&typeof h.owner==='string'&&h.owner.length&&!h.owner.includes('\0')&&typeof h.id==='string'&&h.id.length===64&&/^[0-9a-f]{64}$/.test(h.id),'expected original prepared Compose inspection');
 composeEvidence(h,h.owner,h.id,h.pin,index);
 return {schema:COMPOSE,owner:h.owner,resource:resourceOf(resource),pin:h.pin};
}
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
 recordComposeAdoption(resource,review,index,{key}={}){check(Number.isInteger(index)&&index>=0&&index<256,'invalid selected index');return this.#record(composeTarget(resource,review,index),review.id,'adopt',key,index,null,null);}
 recordUndo(id,{key}={}){const a=this.get(id);check(a.phase==='confirmed'&&a.action==='adopt','undo needs confirmed adoption intent');return this.#record(a.target,a.review_id,'undo',key,null,a.key,a.receipt.id);}
 #claim(id,schema=REGISTERED){const before=this.#write(()=>{const a=this.#get(id);check(a.target?.schema===schema,'wrong intent dispatch API');check(a.phase==='staged','intent already claimed; reconcile, never redispatch');check(Number(this.#db.prepare("UPDATE main.janus_client_intents SET phase='uncertain' WHERE id=? AND phase='staged'").run(id).changes)===1,'intent already claimed');return a;});const a=this.get(id);check(same(a,{...before,phase:'uncertain'}),'intent changed after claim; no dispatch');return a;}
 async #receipt(a,c){check(c.owner===a.owner,'different application owner');const receipt=await c.recover(a.review_id,a.action,a.key),h=await c.inspect(a.review_id);check(h.owner===a.owner&&h.id===a.review_id&&h.requests?.[a.action]===a.key&&same(h[a.action],receipt),'unconfirmed receipt identity');check(record(receipt)&&['id','key','base','state','input','quote','parent'].every(k=>Object.hasOwn(receipt,k))&&typeof receipt.id==='string'&&receipt.id&&num(receipt.base)&&receipt.key===(a.action==='adopt'?'ha':'hu')+a.review_id.slice(0,30)&&record(receipt.state),'invalid confirmed receipt shape');if(a.action==='adopt')check(['adopted','reversed'].includes(h.status)&&h.index===a.index&&receipt.parent===null&&record(receipt.input)&&record(receipt.quote),'different selected adoption');else check(h.status==='reversed'&&h.requests?.adopt===a.parent_key&&h.adopt?.id===a.parent_receipt&&receipt.parent===a.parent_receipt&&receipt.input===null&&receipt.quote===null,'different reversal parent');return receipt;}
 #confirm(a,receipt){this.#write(()=>{const now=this.#get(a.id);check(['owner','review_id','action','key','target','index','parent_key','parent_receipt'].every(k=>same(now[k],a[k])),'intent changed');if(now.phase==='confirmed')check(same(now.receipt,receipt),'conflicting confirmed receipt');else{check(now.phase==='uncertain','intent not claimed');check(Number(this.#db.prepare("UPDATE main.janus_client_intents SET phase='confirmed',receipt_json=? WHERE id=? AND phase='uncertain'").run(raw(receipt),a.id).changes)===1,'intent changed');}});return this.get(a.id);}
 async dispatch(id){const a=this.#claim(id),c=await client(a.target);let receipt;try{check(c.owner===a.owner,'different application owner');if(a.action==='adopt')await c.approveKeyed(a.review_id,a.index,a.key);else await c.undoKeyed(a.review_id,a.key,a.parent_key);receipt=await this.#receipt(a,c);}finally{await c.close();}return this.#confirm(a,receipt);}
 async reconcile(id){const a=this.get(id);check(a.target?.schema===REGISTERED,'wrong intent reconciliation API');if(a.phase==='confirmed')return a;check(a.phase==='uncertain','intent not dispatched');const c=await client(a.target);let receipt;try{receipt=await this.#receipt(a,c);}finally{await c.close();}return this.#confirm(a,receipt);}

 #composeContext(a,resource,c){check(a.target?.schema===COMPOSE&&a.target.resource===resourceOf(resource)&&a.target.owner===a.owner&&c?.owner===a.owner,'different original Compose resource or owner');}
 #composeParent(a){
  this.#ready();
  const p=decode(this.#db.prepare('SELECT '+fields+' FROM main.janus_client_intents WHERE owner=? AND request_key=?').get(a.owner,a.parent_key));
  check(p.action==='adopt'&&p.phase==='confirmed'&&same(p.target,a.target)&&p.review_id===a.review_id&&p.receipt.id===a.parent_receipt,'different original confirmed Compose adoption');
  return p;
 }
 async #composeReceipt(a,c){
  const h=await c.inspect(a.review_id),b=composeEvidence(h,a.owner,a.review_id,a.target.pin,a.index);
  const r=await c.recover(a.review_id,a.action,a.key);
  check(record(r)&&['id','key','base','state','input','quote','parent'].every(k=>Object.hasOwn(r,k))&&num(r.base)&&h.requests?.[a.action]===a.key&&same(h[a.action],r)&&typeof r.id==='string'&&r.id.length===32&&/^[0-9a-f]{32}$/.test(r.id)&&r.key===(a.action==='adopt'?'ha':'hu')+a.review_id.slice(0,30),'unconfirmed Compose receipt');
  const base=b.spec.base,rev=base.revision;
  if(a.action==='adopt'){
   const i=a.index;
   check(['adopted','reversed'].includes(h.status)&&h.index===i&&r.base===rev&&r.parent===null&&digest(r.state)===digest(project(b,i))&&digest(r.input)===digest(composeInputs(b,a.target.pin)[i])&&digest(r.quote)===digest(h.quotes[i]),'different selected Compose adoption');
  }else {const p=this.#composeParent(a);check(h.status==='reversed'&&h.index===p.index&&same(h.adopt,p.receipt)&&h.requests?.adopt===a.parent_key&&h.adopt?.id===a.parent_receipt&&r.parent===a.parent_receipt&&r.base===rev+1&&r.input===null&&r.quote===null&&digest(r.state)===digest({...base,revision:rev+2}),'different Compose reversal parent or state');}
  return r;
 }
 async dispatchCompose(id,resource,session){
  this.#composeContext(this.get(id),resource,session);
  const a=this.#claim(id,COMPOSE);this.#composeContext(a,resource,session);
  const h=await session.inspect(a.review_id);composeEvidence(h,a.owner,a.review_id,a.target.pin,a.index);
  let ack;
  if(a.action==='adopt'){
   check(h.status==='prepared','Compose review is no longer prepared');
   ack=await session.approve(a.review_id,a.index,a.key);
  }else{
   const p=this.#composeParent(a);check(h.status==='adopted'&&h.index===p.index&&same(h.adopt,p.receipt)&&h.requests?.adopt===a.parent_key&&h.adopt?.id===a.parent_receipt,'different original Compose adoption');
   check(same(await session.recover(a.review_id,'adopt',a.parent_key),h.adopt),'different original Compose adoption');
   ack=await session.undo(a.review_id,a.key,a.parent_key);
  }
  const receipt=await this.#composeReceipt(a,session);check(same(ack,receipt),'unconfirmed Compose acknowledgement');
  return this.#confirm(a,receipt);
 }
 async reconcileCompose(id,resource,session){
  const a=this.get(id);this.#composeContext(a,resource,session);
  if(a.phase==='confirmed')return a;
  check(a.phase==='uncertain','intent not dispatched');
  return this.#confirm(a,await this.#composeReceipt(a,session));
 }
}

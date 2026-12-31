// One open ClassicLevel. All application writers and all sessions use this same queue.
import {randomUUID} from 'node:crypto'
import {localSession} from './engine.mjs'
import {raw,hash,check,num,record} from '../sdk/jh1.mjs'
export {listen} from './async_service.mjs'

const leased=new WeakSet()
const prefix='@janus/1/', ownerKey=prefix+'owner', countKey=prefix+'count'
const row=id=>prefix+'review/'+id, at=i=>prefix+'seq/'+i, inverse=id=>prefix+'prior/'+id
const put=(key,value)=>({type:'put',key,value})
const valid=k=>typeof k==='string'&&k.length&&k.isWellFormed()&&!k.startsWith(prefix)
function checkSet(ops,clock){
  check(Array.isArray(ops)&&ops.length<=1024,'expected at most 1024 changes')
  const keys=new Set()
  for(const op of ops){
    check(record(op)&&Object.keys(op).sort().join(',')===(op.type==='put'?'key,type,value':'key,type'),'use only key, type and optional value')
    check(valid(op.key)&&op.key!==clock&&!keys.has(op.key),'invalid or duplicate key')
    check(op.type==='put'&&op.value!=null||op.type==='del'&&!Object.hasOwn(op,'value'),'invalid put/del')
    keys.add(op.key)
  }
  return JSON.parse(raw(ops))
}
export async function bindLevel(db,app,{contract,clock='revision',create=false,expectedOwner}={}){
  check(db.status==='open'&&db.keyEncoding().name==='utf8'&&db.valueEncoding().name==='json','open UTF-8 / JSON ClassicLevel first')
  check(!leased.has(db)&&valid(clock)&&typeof create==='boolean'&&typeof contract==='string'&&contract,'invalid binding or already bound')
  check(typeof app.view==='function'&&typeof app.plan==='function','expected view and plan')
  leased.add(db)
  try{
    const get=k=>db.getSync(k)
    const spec={store:'keys',clock,gate:'ok',contract}
    const binding={schema:'janus.keys/1',owner:create?randomUUID():expectedOwner,spec}
    check(typeof binding.owner==='string'&&binding.owner,'pin original owner on reopen')
    const verify=()=>check(raw(get(ownerKey)??null)===raw(binding)&&num(get(countKey)),'wrong owner, store or contract')
    const view=get=>{
      const v=app.view(get),rev=get(clock)
      check(record(v)&&!Object.hasOwn(v,clock)&&num(rev),'invalid view or clock')
      raw(v)
      return {...v,[clock]:rev}
    }
    const reader=key=>{check(valid(key),'reserved key');return get(key)}
    view(reader)
    if(create){
      check(!expectedOwner&&!(await db.keys({gte:prefix,lt:'@janus/10',limit:1}).all()).length,'reserved keys in use')
      await db.batch([put(ownerKey,binding),put(countKey,0)],{sync:true})
    }
    verify()
    let tail=Promise.resolve(),pending=0,closed=false,uncertain=false
    function transaction(write,fn){
      check(!closed&&!uncertain&&pending<64,'queue full or owner unavailable')
      pending++
      const job=tail.then(async()=>{
        check(!uncertain,'reopen owner and inspect')
        verify()
        const staged=new Map(),n=get(countKey)
        const read=key=>staged.has(key)?structuredClone(staged.get(key).value):get(key)
        const data={
          get:key=>{check(valid(key),'reserved key');return read(key)},
          stage(ops,id){
            const rev=get(clock)
            check(num(rev+1),'revision exhausted')
            if(id){
              const prior=ops.map(({key})=>{
                const value=get(key)
                return value===undefined?{type:'del',key}:put(key,value)
              })
              raw(prior)
              store(put(inverse(id),prior))
            }
            for(const op of ops)store(op)
            store(put(clock,rev+1))
          }
        }
        function store(op){
          check(write&&!staged.has(op.key),'unexpected duplicate or read-only write')
          staged.set(op.key,op)
        }
        const log={
          get:id=>get(row(id)),
          latest:()=>n?get(row(get(at(n)))):undefined,
          all:()=>Array.from({length:n},(_,i)=>get(row(get(at(i+1))))),
          insert:r=>{
            check(num(n+1)&&!get(row(r.id)),'duplicate or exhausted history')
            store(put(countKey,n+1));store(put(at(n+1),r.id));store(put(row(r.id),r))
          },
          update:r=>store(put(row(r.id),r))
        }
        const result=fn(data,log)
        if(staged.size){
          try{await db.batch([...staged.values()],{sync:true})}
          catch(cause){
            uncertain=true
            throw Object.assign(Error('batch outcome unknown, reopen and inspect',{cause}),{code:'JANUS_UNCONFIRMED'})
          }
        }
        return result
      })
      tail=job.then(()=>{pending--},()=>{pending--})
      return job
    }
    // Reuse the exact write set from the engine's final quote check.
    const callbacks={
      view,
      quote(get,x,tx){
        const {quote,changes}=app.plan(get,x)
        check(record(quote)&&!Object.hasOwn(quote,'effect'),'bad quote')
        tx.selected=checkSet(changes,clock)
        return {...quote,effect:hash(tx.selected)}
      },
      apply(tx,x,id){tx.stage(tx.selected,id)},
      undo(tx,id){tx.stage(checkSet(get(inverse(id)),clock))}
    }
    const session=localSession({identity:binding,archive:[],transaction,app:callbacks,close(){}})
    const {exportReview, ...api}=session
    return Object.freeze({...api,
      update(edit){
        return transaction(true,tx=>{
          tx.stage(checkSet(edit(tx.get),clock))
          return view(tx.get)
        })
      },
      async close(){if(closed)return tail;closed=true;await tail;session.close();leased.delete(db)}
    })
  }catch(e){leased.delete(db);throw e}
}

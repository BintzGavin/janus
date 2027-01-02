import fs from 'node:fs'
import {isAbsolute,join} from 'node:path'
import {randomUUID} from 'node:crypto'
import {connect,read,register as registerNode} from './store.mjs'
import {hash,raw,check,num,record} from './jh1.mjs'
import {composeSnapshot,getComposeQuoteBatch,hasComposeReadBorrow} from './compose_snapshot.mjs'
import * as python from './python.mjs'
export const migrate=python.migrate,importRecheck=python.importRecheck
export function register(project,spec,seed){
  const s=typeof spec==='string'?read(spec):spec
  return s.app.endsWith('.py')?python.register(project,spec,seed):registerNode(project,spec,seed)
}
export const version='0.2.0-rc.16', protocol='janus.local/1'
const token=()=>randomUUID().replaceAll('-','')
const status=r=>r.undo?'reversed':r.adopt?'adopted':'prepared'
function validate(spec,x){
  check(record(x),'choice must be an object')
  for(const [field,range]of Object.entries(spec.fields||{})){
    const v=x[field]
    check(typeof range[0]==='number'?Number.isSafeInteger(v)&&v>=range[0]&&v<=range[1]:range.includes(v),'invalid '+field)
  }
}
function card(r){
  return {id:r.id,prior:r.prior,revision:r.plan.base,status:status(r),index:r.index??null,
          receipt:r.undo?.id??r.adopt?.id??null}
}
function exportReview(dir,r,clock){
  fs.mkdirSync(dir,{mode:0o700})
  function write(name,text){fs.writeFileSync(join(dir,name),text,{flag:'wx',mode:0o600})}
  function part(name,obj){write(r.id+'.'+name,'JH1\n'+hash(obj)+'\n'+raw(obj)+'\n')}
  part('plan',r.plan)
  if(r.adopt)part('apply',{id:r.id,index:r.index})
  if(r.undo)part('undo',{id:r.id,parent:r.adopt.id})
  const receipts=[r.adopt,r.undo].filter(Boolean)
  write('receipts.json',JSON.stringify({id:r.id,info:{owner:r.plan.owner,clock,windowed:false},receipts}))
  return card(r)
}
function changes(a,b){
  const byIndex=a.plan.quotes.map((q,i)=>{
    const next=b.plan.quotes[i],changes={}
    for(const k of Object.keys(q))if(Number.isSafeInteger(q[k])&&Number.isSafeInteger(next[k])&&q[k]!==next[k])changes[k]=next[k]-q[k]
    const left=q.steps??[],right=next.steps??[]
    let first=null
    for(let j=0;j<Math.max(left.length,right.length);j++){
      if(raw(left[j]??null)!==raw(right[j]??null)){
        first={event:j+1,from:left[j]??null,to:right[j]??null}
        break
      }
    }
    return {changes,first}
  })
  return {previousWinner:a.winner,byIndex}
}
function result(r,changed=false){
  return {...card(r),changed,delta:r.delta??null,metric:r.metric,order:r.order,winner:r.winner,quotes:r.plan.quotes}
}
export async function open(work){
  if(python.pythonProject(work))return python.remote(work,protocol,version)
  return localSession(await connect(work))
}
function confirmedReceipt(h,owner,id,action,key){
  check(['adopt','undo'].includes(action)&&typeof key==='string'&&key,'expected adopt or undo and request key')
  check(h.owner===owner&&h.id===id&&h.requests?.[action]===key&&h[action],
        'no matching confirmed receipt, inspect the original decision')
  if(action==='undo')check(h.undo.parent===h.adopt.id,'wrong parent')
  return h[action]
}
function localSession({app,identity,archive,transaction,close,receiptOperations=false,comparisonInput=false}){
  const {spec,owner}=identity,{clock,gate}=spec
  let closed=false
  function run(op,id,index,options){
    check(!closed,'session closed')
    const borrow=comparisonInput&&process.env.JANUS_EXPERIMENTAL_COMPOSE_READ_BORROW==='1'&&hasComposeReadBorrow(app)
    // These results are assembled exclusively from already detached values.
    // Keep the first journal clone and fresh view clone for external storage.
    const detachedResult=borrow&&['state','inspect','composeSnapshot'].includes(op)
    return transaction(['review','resume','approve','undo'].includes(op),(data,log)=>{
      function reading(fn){
        if(spec.store==='json')return fn(structuredClone(data))
        data.exec('PRAGMA query_only=ON')
        try{return fn(data)}finally{data.exec('PRAGMA query_only=OFF')}
      }
      function view(){
        const viewed=reading(d=>app.view(d)),s=borrow?viewed:structuredClone(viewed)
        check(num(s[clock]),'invalid revision')
        return s
      }
      function quote(x){
        const q=structuredClone(reading(d=>app.quote(d,structuredClone(x))))
        check(record(q)&&typeof q[gate]==='boolean','missing eligibility')
        return q
      }
      function saved(r){
        check(r&&r.plan.owner===owner&&hash(r.plan)===r.id,'unknown or damaged decision')
        return r
      }
      function inspectDetails(r){
        return {...result(r),owner,...(r.native?{requests:r.native}:{}),inputs:r.plan.inputs,before:r.before,adopt:r.adopt??null,undo:r.undo??null}
      }
      function create(inputs,metric,order,prior,parent){
        check(Array.isArray(inputs)&&inputs.length>0&&inputs.length<=256&&raw(inputs).length<=240000,'invalid alternatives')
        check(typeof metric==='string'&&metric&&['max','min'].includes(order),'choose metric and min or max')
        const xs=JSON.parse(raw(inputs)),s=view()
        xs.forEach(x=>validate(spec,x))
        // Only the internal identity-view Compose app installs this hook.
        // s is the freshly loaded transaction view, never a cached view.
        // Generic application quote callbacks retain their exact old order,
        // isolated input/state clones and verification.
        const batch=comparisonInput&&process.env.JANUS_EXPERIMENTAL_COMPOSE_BATCH_QUOTES==='1'?getComposeQuoteBatch(app):undefined
        const quotes=batch?batch(s,xs).map(q=>{
          q=structuredClone(q)
          check(record(q)&&typeof q[gate]==='boolean','missing eligibility')
          return q
        }):xs.map(quote)
        check(quotes.length===xs.length,'missing eligibility')
        let winner=null
        quotes.forEach((q,i)=>{
          if(!q[gate])return
          check(Number.isSafeInteger(q[metric]),'expected integer '+metric)
          if(winner===null||(order==='max'?q[metric]>quotes[winner][metric]:q[metric]<quotes[winner][metric]))winner=i
        })
        const plan={v:1,kind:'decision',owner,nonce:token(),generation:null,base:s[clock],inputs:xs,quotes}
        const r={id:hash(plan),prior,metric,order,winner,plan,before:s}
        if(parent)r.delta=changes(parent,r)
        raw(s)
        log.insert(r)
        return r
      }
      if(op==='state')return view()
      if(op==='composeSnapshot'){
        // Only local Compose memory/document providers expose this private operation.
        // Read and validate current view and selected/latest evidence from ONE isolated pair.
        // The later write transaction still does its normal fresh view/CAS checks.
        check(comparisonInput&&!archive.length,'unsupported comparison snapshot')
        const state=view(),latest=id===undefined?log.latest():saved(log.get(id))
        return {state,latest:latest?inspectDetails(saved(latest)):null}
      }
      if(op==='history'){
        const rows=borrow&&log.historyRows?log.historyRows():log.all()
        return structuredClone(archive.map(x=>x.card)).concat(rows.map((r,j)=>{
          const superseded=status(r)==='prepared'&&j<rows.length-1
          return {...card(r),superseded,displayStatus:superseded?'superseded':status(r),
            winner:r.winner,metric:r.metric,order:r.order,value:r.winner===null?null:r.plan.quotes[r.winner][r.metric]}
        }))
      }
      const tail=archive.at(-1)
      if(tail){
        const old=id&&archive.find(x=>x.card.id===id)
        if(old){
          check(op==='inspect','archived approval cannot authorize a new action')
          return structuredClone(old.details)
        }
        if(op==='resume'&&!log.latest()){
          return result(create(tail.details.inputs,'score','max',tail.card.id),true)
        }
      }
      if(op==='review')return result(create(options.inputs,options.metric,options.order,(borrow&&log.latestId?log.latestId():log.latest()?.id)??tail?.card.id??null))
      let r=saved(id===undefined?log.latest():log.get(id))
      if(op==='exportReview')return exportReview(index,r,clock)
      if(op==='inspect')return inspectDetails(r)
      if(options?.keyed){
        const {key,parent}=options
        const action=op==='approve'?'adopt':'undo'
        const valid=v=>typeof v==='string'&&v.length>0&&v.length<=128&&/^[\x00-\x7f]+$/.test(v)
        check(valid(key),'invalid request key')
        const keys=r.native??={}
        if(r[action])check(keys[action]===key,'already decided by another request')
        if(action==='undo')check(valid(parent)&&keys.adopt===parent&&key!==parent,'wrong approval')
        keys[action]=key
        if(status(r)==='prepared')check(log.latest()?.id===r.id&&raw(view())===raw(r.before),'review changed, recompare')
      }
      if((op==='resume'||op==='approve')&&status(r)==='prepared'){
        const latest=saved(log.latest())
        if(latest.id!==r.id)return result(latest,true)
        if(raw(r.before)!==raw(view()))return result(create(r.plan.inputs,r.metric,r.order,r.id,r),true)
      }
      if(op==='resume')return result(r)
      const undo=op==='undo'
      check(undo||op==='approve','unknown operation')
      if(undo){
        check(r.adopt,'nothing committed')
        if(r.undo)return options?.receipt?r.undo:result(r)
        check(raw(view())===raw(r.adopt.state),'later changes prevent undo')
      }else{
        check(num(index)&&r.plan.quotes[index]?.[gate]===true,'ineligible selection')
        if(r.adopt){check(r.index===index,'different selection');return options?.receipt?r.adopt:result(r)}
        check(raw(quote(r.plan.inputs[index]))===raw(r.plan.quotes[index]),'projection changed')
      }
      const base=r.plan.base+(undo?1:0),input=undo?null:r.plan.inputs[index]
      const action=undo?app.undo(data):app.apply(data,structuredClone(input))
      check(!action?.then,'callbacks must be synchronous')
      const state=view()
      check(state[clock]===base+1,'expected exactly one revision')
      if(undo)check(raw(state)===raw({...r.before,[clock]:base+1}),'undo did not restore application view')
      const event={id:token(),key:(undo?'hu':'ha')+r.id.slice(0,30),base,state,input,
                   quote:undo?null:r.plan.quotes[index],parent:undo?r.adopt.id:null}
      raw(event)
      if(undo)r.undo=event
      else{r.index=index;r.adopt=event}
      log.update(r)
      return options?.receipt?event:result(r)
    },detachedResult)
  }
  return Object.freeze({owner,protocol,version,
    state:()=>run('state'),history:()=>run('history'),inspect:id=>run('inspect',id),
    ...(comparisonInput?{[composeSnapshot]:id=>run('composeSnapshot',id)} :{}),
    recover:(id,action,key)=>confirmedReceipt(run('inspect',id),owner,id,action,key),
    review:(inputs,metric,order='max')=>run('review',undefined,undefined,{inputs,metric,order}),
    exportReview:(id,dir)=>run('exportReview',id,dir),
    resume:()=>run('resume'),
    approve:(id,i)=>{check(typeof id==='string','decision id required');return run('approve',id,i)},
    approveKeyed:(id,i,key)=>{check(typeof id==='string','decision id required');return run('approve',id,i,{keyed:true,key})},
    undoKeyed:(id,key,parent)=>{check(typeof id==='string','decision id required');return run('undo',id,undefined,{keyed:true,key,parent})},
    undo:id=>{check(typeof id==='string','decision id required');return run('undo',id)},
    ...(receiptOperations?{
      approveReceiptKeyed:(id,i,key)=>{check(typeof id==='string','decision id required');return run('approve',id,i,{keyed:true,key,receipt:true})},
      undoReceiptKeyed:(id,key,parent)=>{check(typeof id==='string','decision id required');return run('undo',id,undefined,{keyed:true,key,parent,receipt:true})}
    }:{}),
    close(){if(!closed){closed=true;close()}}
  })
}
export async function history(project){
  const c=await open(project)
  try{return c.history()}finally{c.close()}
}

// Await all operations on either runtime. The Node owner stays in-process.
export async function openSession(work){
  return python.pythonProject(work)?python.persistent(work,protocol,version):open(work)
}

// A live, process-lifetime state owner. A restart creates a new identity.
export function memoryProvider(initial,app,{clock='revision',gate='ok'}={}){
  const identity={owner:randomUUID(),spec:{store:'json',clock,gate}}
  const rows=new Map()
  let current=structuredClone(initial),last,active=true,busy=false
  function view(s){
    const v=app.view(structuredClone(s))
    check(num(v[clock]),'invalid application revision')
    raw(v)
    return v
  }
  view(current)
  function transaction(write,fn,detachedResult=false){
    check(active&&!busy,'memory provider closed or busy')
    busy=true
    try{
      const draft=write?structuredClone(current):current
      let next
      const log={
        get:key=>structuredClone(rows.get(key)),
        latest:()=>structuredClone(rows.get(last)),
        all:()=>Array.from(rows.values(),v=>structuredClone(v)),
        // Only localSession's exact internal read-borrow branch uses these.
        // History maps private rows to cards; the returned cards are cloned.
        historyRows:()=>Array.from(rows.values()),latestId:()=>last,
        insert:r=>{check(!rows.has(r.id),'duplicate review');next=r},
        update:r=>{check(rows.has(r.id),'missing review');next=r}
      }
      const result=detachedResult?fn(draft,log):structuredClone(fn(draft,log))
      if(write){
        const state=structuredClone(draft)
        if(next){
          const body=structuredClone(next)
          if(!rows.has(body.id))last=body.id
          rows.set(body.id,body)
        }
        current=state
      }
      return result
    }finally{busy=false}
  }
  const session=localSession({app,identity,archive:[],transaction,comparisonInput:true,close(){active=false}})
  function update(edit){
    return transaction(true,draft=>{
      const old=view(draft)[clock]
      check(!edit(draft)?.then,'synchronous update required')
      const v=view(draft)
      check(v[clock]===old+1,'expected exactly one revision')
      return v
    })
  }
  return Object.freeze({...session,update})
}

export async function listen(path,provider){
  return (await import('./janus_service.mjs')).listen(path,provider)
}
export async function attach(path,owner,options){
  return (await import('./janus_service.mjs')).attach(path,owner,options)
}

// One client shape. Transport selection never changes the pinned owner.
export async function client(target){
  const d=typeof target==='string'?read(target):target
  check(record(d)&&d.schema==='janus.target/1'&&typeof d.owner==='string'&&d.owner.length>0&&
    ['owner,project,schema','owner,schema,socket'].includes(Object.keys(d).sort().join(',')),'invalid Janus target')
  if(Object.hasOwn(d,'socket'))return withRecovery(await attach(d.socket,d.owner))
  check(typeof d.project==='string'&&isAbsolute(d.project),'expected absolute project path')
  const c=await openSession(d.project)
  if(c.owner!==d.owner){await c.close();throw Error('different project owner')}
  return withRecovery(c)
}
function withRecovery(c){
  return Object.freeze({...c,async recover(id,action,key){
    return confirmedReceipt(await c.inspect(id),c.owner,id,action,key)
  }})
}

// Storage supplies an isolated read and one synchronous compare-and-swap of the whole pair.
export function documentProvider(storage,app,{contract,create=false,clock='revision',gate='ok'}={}){
  check(typeof create==='boolean'&&[contract,clock,gate].every(x=>typeof x==='string'&&x.length),'expected document contract')
  for(const op of ['view','quote','apply','undo'])check(typeof app[op]==='function','missing '+op)
  const spec={store:'json',clock,gate,contract}
  const load=()=>{
    const pair=storage.read()
    check(record(pair)&&record(pair.state),'invalid application document')
    return pair
  }
  const save=(prior,pair)=>{
    check(storage.commit(prior,pair)===true,'document changed; reopen and inspect before another decision')
  }
  function view(data){
    const v=app.view(structuredClone(data))
    check(num(v[clock]),'invalid revision')
    raw(v)
    return v
  }
  const first=load()
  view(first.state)
  const owner=create?randomUUID():first.meta?.owner
  function verify({meta}){
    check(meta?.schema==='janus.document/1'&&typeof owner==='string'&&owner&&meta.owner===owner&&
      raw(meta.spec)===raw(spec)&&num(meta.serial)&&Array.isArray(meta.reviews),'wrong document owner or application contract')
  }
  if(create){
    check(first.meta===undefined,'document already enabled')
    save(first,{state:first.state,meta:{schema:'janus.document/1',owner,spec,serial:0,reviews:[]}})
  }else verify(first)
  let alive=true,busy=false
  function transaction(write,fn,detachedResult=false){
    check(alive&&!busy,'document closed or busy')
    busy=true
    try{
      const prior=load()
      verify(prior)
      const rows=prior.meta.reviews
      const state=write?structuredClone(prior.state):prior.state
      let change
      const log={
        get:id=>structuredClone(rows.find(r=>r.id===id)),
        latest:()=>structuredClone(rows.at(-1)),
        all:()=>rows,
        insert:r=>{check(!rows.some(x=>x.id===r.id),'duplicate review');change={at:rows.length,row:r}},
        update:r=>{const at=rows.findIndex(x=>x.id===r.id);check(at>=0,'missing review');change={at,row:r}}
      }
      const value=detachedResult?fn(state,log):structuredClone(fn(state,log))
      if(change||(write&&JSON.stringify(state)!==JSON.stringify(prior.state))){
        check(write&&num(prior.meta.serial+1),'cannot write document')
        const reviews=rows.slice()
        if(change)reviews[change.at]=structuredClone(change.row)
        save(prior,{state:structuredClone(state),meta:{...prior.meta,serial:prior.meta.serial+1,reviews}})
      }
      return value
    }finally{busy=false}
  }
  const c=localSession({app,identity:{owner,spec},archive:[],transaction,comparisonInput:true,close(){alive=false}})
  return Object.freeze({...c,update(edit){
    return transaction(true,state=>{
      const prior=view(state)[clock]
      check(!edit(state)?.then,'synchronous update required')
      const next=view(state)
      check(next[clock]===prior+1,'expected exactly one revision')
      return next
    })
  }})
}
export async function bindJson(path,app,options){
  const {fileStore}=await import('./janus_document.mjs')
  return documentProvider(fileStore(path),app,options)
}


export async function bindSqliteDocument(db,app,options){
  const {sqliteDocumentStore}=await import('./janus_sqlite_document.mjs')
  const {table,id,...binding}=options
  return documentProvider(sqliteDocumentStore(db,{table,id}),app,binding)
}

// Experimental awaitable document provider. The application owns an isolated
// snapshot and atomic CAS of state, owner metadata and decision journal.
export async function asyncDocumentProvider(storage,app,{contract,create=false,clock='revision',gate='ok'}={}){
  check(typeof create==='boolean'&&[contract,clock,gate].every(x=>typeof x==='string'&&x.length),'expected document contract')
  for(const op of ['view','quote','apply','undo'])check(typeof app[op]==='function','missing '+op)
  check(storage&&typeof storage.read==='function'&&typeof storage.commit==='function','expected async document storage')
  const spec={store:'json',clock,gate,contract}
  let uncertain=false
  const load=async()=>{
    const pair=await storage.read()
    check(record(pair)&&record(pair.state),'invalid application document')
    return pair // adapter MUST provide an isolated snapshot
  }
  async function save(prior,pair){
    let result
    try{result=await storage.commit(prior,pair)}catch(cause){
      uncertain=true
      throw Error('document commit outcome uncertain; reopen and inspect the original owner before another decision',{cause})
    }
    if(result!==true&&result!==false){uncertain=true;throw Error('document commit outcome uncertain; storage returned a non-boolean result')}
    check(result===true,'document changed; reopen and inspect before another decision')
  }
  function view(data){
    const v=app.view(structuredClone(data))
    check(num(v[clock]),'invalid revision')
    raw(v)
    return v
  }
  const first=await load()
  view(first.state)
  const owner=create?randomUUID():first.meta?.owner
  function verify({meta}){
    check(meta?.schema==='janus.document/1'&&typeof owner==='string'&&owner&&meta.owner===owner&&
      raw(meta.spec)===raw(spec)&&num(meta.serial)&&Array.isArray(meta.reviews),'wrong document owner or application contract')
  }
  if(create){
    check(first.meta===undefined,'document already enabled')
    try{await save(first,{state:first.state,meta:{schema:'janus.document/1',owner,spec,serial:0,reviews:[]}})}
    catch(error){if(uncertain)error.owner=owner;throw error}
  }else verify(first)
  let alive=true,busy=false
  async function transaction(write,fn,detachedResult=false){
    check(alive&&!busy,'document closed or busy')
    check(!write||!uncertain,'document commit outcome uncertain; reopen and inspect the original owner before another decision')
    busy=true
    try{
      const prior=await load()
      verify(prior)
      const rows=prior.meta.reviews,state=write?structuredClone(prior.state):prior.state
      let change
      const log={
        get:id=>structuredClone(rows.find(r=>r.id===id)),
        latest:()=>structuredClone(rows.at(-1)),
        all:()=>rows,
        insert:r=>{check(!rows.some(x=>x.id===r.id),'duplicate review');change={at:rows.length,row:r}},
        update:r=>{const at=rows.findIndex(x=>x.id===r.id);check(at>=0,'missing review');change={at,row:r}}
      }
      const value=detachedResult?fn(state,log):structuredClone(fn(state,log))
      if(change||(write&&JSON.stringify(state)!==JSON.stringify(prior.state))){
        check(write&&num(prior.meta.serial+1),'cannot write document')
        const reviews=rows.slice()
        if(change)reviews[change.at]=structuredClone(change.row)
        await save(prior,{state:structuredClone(state),meta:{...prior.meta,serial:prior.meta.serial+1,reviews}})
      }
      return value
    }finally{busy=false}
  }
  const c=localSession({app,identity:{owner,spec},archive:[],transaction,receiptOperations:true,comparisonInput:true,close(){alive=false}})
  return Object.freeze({...c,recover:async(id,action,key)=>confirmedReceipt(await c.inspect(id),owner,id,action,key),close(){check(!busy,'document busy');c.close()},update(edit){
    return transaction(true,state=>{
      const prior=view(state)[clock]
      check(!edit(state)?.then,'synchronous update required')
      const next=view(state)
      check(next[clock]===prior+1,'expected exactly one revision')
      return next
    })
  }})
}

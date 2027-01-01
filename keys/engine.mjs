// RC11 Keys 1 local decision engine. Only the internal provider surface is retained.
import fs from 'node:fs'
import {isAbsolute,join} from 'node:path'
import {randomUUID} from 'node:crypto'
import {hash,raw,check,num,record} from '../sdk/jh1.mjs'
export const version='0.2.0-rc.15', protocol='janus.local/1'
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
export function localSession({app,identity,archive,transaction,close}){
  const {spec,owner}=identity,{clock,gate}=spec
  let closed=false
  function run(op,id,index,options){
    check(!closed,'session closed')
    return transaction(['review','resume','approve','undo'].includes(op),(data,log)=>{
      function reading(fn){
        if(spec.store==='keys')return fn(data.get)
        if(spec.store==='json')return fn(structuredClone(data))
        data.exec('PRAGMA query_only=ON')
        try{return fn(data)}finally{data.exec('PRAGMA query_only=OFF')}
      }
      function view(){
        const s=structuredClone(reading(d=>app.view(d)))
        check(num(s[clock]),'invalid revision')
        return s
      }
      function quote(x){
        const q=structuredClone(reading(d=>app.quote(d,structuredClone(x),data)))
        check(record(q)&&typeof q[gate]==='boolean','missing eligibility')
        return q
      }
      function saved(r){
        check(r&&r.plan.owner===owner&&hash(r.plan)===r.id,'unknown or damaged decision')
        return r
      }
      function create(inputs,metric,order,prior,parent){
        check(Array.isArray(inputs)&&inputs.length>0&&inputs.length<=256&&raw(inputs).length<=240000,'invalid alternatives')
        check(typeof metric==='string'&&metric&&['max','min'].includes(order),'choose metric and min or max')
        const xs=JSON.parse(raw(inputs)),s=view()
        xs.forEach(x=>validate(spec,x))
        const quotes=xs.map(quote)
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
      if(op==='history'){
        const rows=log.all()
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
      if(op==='review')return result(create(options.inputs,options.metric,options.order,log.latest()?.id??tail?.card.id??null))
      let r=saved(id===undefined?log.latest():log.get(id))
      if(op==='exportReview')return exportReview(index,r,clock)
      if(op==='inspect')return {...result(r),owner,...(r.native?{requests:r.native}:{}),inputs:r.plan.inputs,before:r.before,adopt:r.adopt??null,undo:r.undo??null}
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
        if(r.undo)return result(r)
        check(raw(view())===raw(r.adopt.state),'later changes prevent undo')
      }else{
        check(num(index)&&r.plan.quotes[index]?.[gate]===true,'ineligible selection')
        if(r.adopt){check(r.index===index,'different selection');return result(r)}
        check(raw(quote(r.plan.inputs[index]))===raw(r.plan.quotes[index]),'projection changed')
      }
      const base=r.plan.base+(undo?1:0),input=undo?null:r.plan.inputs[index]
      const action=undo?app.undo(data,r.id):app.apply(data,structuredClone(input),r.id)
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
      return result(r)
    })
  }
  return Object.freeze({owner,protocol,version,
    state:()=>run('state'),history:()=>run('history'),inspect:id=>run('inspect',id),
    review:(inputs,metric,order='max')=>run('review',undefined,undefined,{inputs,metric,order}),
    exportReview:(id,dir)=>run('exportReview',id,dir),
    resume:()=>run('resume'),
    approve:(id,i)=>{check(typeof id==='string','decision id required');return run('approve',id,i)},
    approveKeyed:(id,i,key)=>{check(typeof id==='string','decision id required');return run('approve',id,i,{keyed:true,key})},
    undoKeyed:(id,key,parent)=>{check(typeof id==='string','decision id required');return run('undo',id,undefined,{keyed:true,key,parent})},
    undo:id=>{check(typeof id==='string','decision id required');return run('undo',id)},
    close(){if(!closed){closed=true;close()}}
  })
}

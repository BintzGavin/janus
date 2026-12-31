import {client} from '../sdk/janus.mjs'
declare const process:{argv:string[]}
const [, ,target,op,id,arg,key]=process.argv
const c=await client<{policy:string},{cost:number,ok:boolean},{revision:number}>(target)
try{
  if(op==='review'){
    const choices=['tariff','departure','reserve'].map(policy=>({policy}))
    console.log(JSON.stringify(await c.review(choices,'cost','min')))
  }else if(op==='approve')console.log(JSON.stringify(await c.approveKeyed(id,Number(arg),key)))
  else if(op==='undo')console.log(JSON.stringify(await c.undoKeyed(id,arg,key)))
  else if(op==='recover'&&(arg==='adopt'||arg==='undo'))console.log(JSON.stringify(await c.recover(id,arg,key)))
  else if(op==='inspect')console.log(JSON.stringify(await c.inspect(id)))
  else if(op==='state'||op==='history'||op==='resume') console.log(JSON.stringify(await c[op]()))
  else throw Error('explicit action required')
}finally{await c.close()}

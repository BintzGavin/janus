import {register,open,version,protocol} from './janus.mjs'
import {read} from './store.mjs'
import {createInterface} from 'node:readline'
const print=x=>process.stdout.write(JSON.stringify(x)+'\n')
const ops={exportReview:2,state:0,history:0,review:[2,3],approve:2,approveKeyed:3,undoKeyed:3,inspect:1,resume:0,undo:1}
function invoke(c,op,args){
  if(!Object.hasOwn(ops,op)||!Array.isArray(args)||![ops[op]].flat().includes(args.length))throw Error('invalid operation or arity')
  return c[op](...args)
}
async function serve(c){
  const lines=createInterface({input:process.stdin,terminal:false})
  print({protocol,version,owner:c.owner})
  for await(const line of lines){
    let q
    try{
      q=JSON.parse(line)
      if(q.protocol!==protocol||q.owner!==c.owner||!Number.isSafeInteger(q.seq))throw Error('protocol or owner mismatch')
      print({protocol,seq:q.seq,owner:c.owner,result:invoke(c,q.op,q.args)})
    }catch(e){print({protocol,seq:q?.seq,owner:c.owner,error:e.message})}
  }
}
async function main([op,work,...args]){
  if(op==='version')return print({version,protocol})
  if(!work||op==='--help')return console.log(
    'janus register PROJECT SPEC SEED\njanus review PROJECT CHOICES METRIC [min|max]\njanus resume PROJECT\njanus approve PROJECT ID INDEX\njanus inspect PROJECT ID\njanus history PROJECT\njanus state PROJECT\njanus undo PROJECT ID\njanus export PROJECT ID NEW_DIRECTORY\njanus version')
  if(op==='register'){
    if(args.length!==2)throw Error('provide spec and closed seed')
    const {owner,spec}=register(work,...args)
    return print({owner,store:spec.store,protocol})
  }
  const c=await open(work)
  try{
    if(op==='serve')return await serve(c)
    if(op==='review')args[0]=read(args[0])
    if(op==='approve'){
      if(!/^(0|[1-9][0-9]*)$/.test(args[1]))throw Error('expected zero-based index')
      args[1]=Number(args[1])
    }
    print(invoke(c,op==='export'?'exportReview':op,args))
  }finally{c.close()}
}
try{await main(process.argv.slice(2))}
catch(e){console.error(e.message);process.exitCode=1}

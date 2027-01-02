import {check,record} from './jh1.mjs'
import {STORAGE_LIMIT} from './janus_storage_frame.mjs'
export {STORAGE_LIMIT}
export function storageRequest(request){
  const input=Buffer.from(JSON.stringify(request)+'\n','utf8')
  check(input.length<=STORAGE_LIMIT,'storage request exceeds 8 MiB')
  return input
}
export function storageReply(bytes){
  const row=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes)
  check(row.endsWith('\n')&&!row.slice(0,-1).includes('\n')&&!row.includes('\r'),'expected exactly one storage JSON line')
  // Parse only the value: JSON.parse on the outer object would silently
  // collapse contradictory duplicate result acknowledgements.
  const prefix=/^[ \t]*\{[ \t]*"result"[ \t]*:[ \t]*/.exec(row)
  let end=row.length-2
  while(row[end]===' '||row[end]==='\t')end--
  check(prefix&&row[end]==='}'&&end>=prefix[0].length,'invalid storage reply envelope')
  return JSON.parse(row.slice(prefix[0].length,end))
}
export function storageTransport(exchange){
  return Object.freeze({
    async read(){const x=await exchange({op:'read',args:[]});check(record(x)&&record(x.state)&&(x.meta===undefined||record(x.meta)),'invalid storage snapshot');return x},
    async commit(prior,next){const x=await exchange({op:'commit',args:[prior,next]});check(x===true||x===false,'storage did not confirm CAS result');return x}
  })
}

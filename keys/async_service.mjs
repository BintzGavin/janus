// Keys 1 asynchronous listener for one outstanding request.
// Trusted serial JSONL operation stream. No filesystem RPC, registration or reconnect.
import net from 'node:net'
import {lstatSync,statSync} from 'node:fs'
import {dirname,isAbsolute} from 'node:path'
import {check} from '../sdk/jh1.mjs'
const protocol='janus.ipc/1'
const ops={state:[0],review:[2,3],history:[0],inspect:[1],approve:[2],approveKeyed:[3],undoKeyed:[3],resume:[0],undo:[1]}
const requestLimit=1024*1024,responseLimit=requestLimit*8
const pack=x=>Buffer.from(JSON.stringify(x,(_,v)=>{
  check(typeof v!=='number'||Number.isSafeInteger(v),'use safe integers')
  return v
})+'\n')

function frames(socket,limit,receive){
  let bytes=0,parts=[]
  socket.on('data',chunk=>{
    try{
      while(chunk.length){
        const end=chunk.indexOf(10)
        const part=end<0?chunk:chunk.subarray(0,end)
        bytes+=part.length
        check(bytes+1<=limit,'oversized message')
        parts.push(part)
        if(end<0)return
        const value=JSON.parse(Buffer.concat(parts,bytes).toString('utf8'))
        bytes=0;parts=[]
        receive(value)
        chunk=chunk.subarray(end+1)
      }
    }catch{socket.destroy()}
  })
}
export async function listen(path,provider){
  check(isAbsolute(path)&&Buffer.byteLength(path)<=107&&!(statSync(dirname(path)).mode&0o077)&&
    !lstatSync(path,{throwIfNoEntry:false}),'use a new absolute socket path inside a private directory')
  const owner=provider.owner
  check(typeof owner==='string'&&owner,'missing owner')
  const sockets=new Set()
  const server=net.createServer(socket=>{
    sockets.add(socket)
    socket.once('close',()=>sockets.delete(socket))
    socket.on('error',()=>socket.destroy())
    socket.write(pack({protocol,owner}))
    let seq=0,active=false
    frames(socket,requestLimit,q=>{
      check(!active,'one outstanding request')
      active=true
      respond(q).catch(()=>socket.destroy()).finally(()=>{active=false})
    })
    async function respond(q){
      check(q.owner===owner&&q.protocol===protocol&&q.seq===++seq,'wrong session')
      const {op,args}=q
      let reply={protocol,owner,seq}
      try{
        check(provider.owner===owner&&Object.hasOwn(ops,op)&&Array.isArray(args)&&ops[op].includes(args.length),'invalid operation or arity')
        reply.result=await provider[op](...args)
      }catch(e){if(e.code==='JANUS_UNCONFIRMED')return socket.destroy()
        reply={protocol,owner,seq,error:String(e.message)}}
      const buf=pack(reply)
      if(buf.length>responseLimit)return socket.destroy()
      if(!socket.write(buf)){socket.pause();socket.once('drain',()=>socket.resume())}
    }
  })
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(path,resolve)})
  return {async close(){
    for(const peer of sockets)peer.destroy()
    await new Promise(resolve=>server.close(resolve))
  }}
}


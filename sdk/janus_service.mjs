// Trusted serial JSONL operation stream. No filesystem RPC, registration or reconnect.
import net from 'node:net'
import {lstatSync,statSync} from 'node:fs'
import {dirname,isAbsolute} from 'node:path'
import {check} from './jh1.mjs'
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
    let seq=0
    frames(socket,requestLimit,q=>{
      check(q.owner===owner&&q.protocol===protocol&&q.seq===++seq,'wrong session')
      const {op,args}=q
      let reply={protocol,owner,seq}
      try{
        check(provider.owner===owner&&Object.hasOwn(ops,op)&&Array.isArray(args)&&ops[op].includes(args.length),'invalid operation or arity')
        reply.result=provider[op](...args)
        check(!reply.result?.then,'expected synchronous provider')
      }catch(e){reply={protocol,owner,seq,error:String(e.message)}}
      const buf=pack(reply)
      if(buf.length>responseLimit)return socket.destroy()
      if(!socket.write(buf)){socket.pause();socket.once('drain',()=>socket.resume())}
    })
  })
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(path,resolve)})
  return {async close(){
    for(const peer of sockets)peer.destroy()
    await new Promise(resolve=>server.close(resolve))
  }}
}

export async function attach(path,owner,{timeoutMs=10000}={}){
  check(isAbsolute(path)&&Buffer.byteLength(path)<=107&&typeof owner==='string'&&owner,'use absolute socket path and pinned owner')
  const socket=net.createConnection(path)
  let seq=0,waiter,closed=false
  const ended=new Promise(resolve=>socket.once('close',resolve))
  function abort(){
    closed=true
    if(waiter){
      const {reject,timer}=waiter
      waiter=null
      clearTimeout(timer)
      const error=Error(seq?'reply unavailable; inspect the same owner before any further change':'different or unavailable service owner or protocol')
      error.code=seq?'JANUS_REPLY_UNAVAILABLE':'JANUS_ATTACH_FAILED'
      reject(error)
    }
    socket.destroy()
  }
  function next(buf){
    return new Promise((resolve,reject)=>{
      waiter={resolve,reject,timer:setTimeout(abort,timeoutMs)}
      if(buf)socket.write(buf)
    })
  }
  socket.on('close',abort)
  socket.on('error',abort)
  frames(socket,responseLimit,r=>{
    if(!waiter||r.protocol!==protocol||r.owner!==owner||
       (seq===0?r.seq!==undefined:r.seq!==seq||Object.hasOwn(r,'result')===Object.hasOwn(r,'error')))return abort()
    const {resolve,reject,timer}=waiter
    waiter=null
    clearTimeout(timer)
    if(Object.hasOwn(r,'error'))reject(Error(r.error))
    else resolve(r.result)
  })
  try{await next()}catch(e){abort();throw e}
  const client={owner,protocol,async close(){if(!closed)abort();await ended}}
  for(const op of Object.keys(ops))client[op]=async(...args)=>{
    check(!closed&&!waiter,closed?'session closed':'session busy')
    check(ops[op].includes(args.length),'invalid arity')
    const buf=pack({protocol,owner,seq:seq+1,op,args})
    check(buf.length<=requestLimit,'request too large')
    seq++
    return next(buf)
  }
  return Object.freeze(client)
}

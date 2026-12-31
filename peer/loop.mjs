// Janus Local RC12 optional transport. Only IPv4 loopback. No automatic retry.
import tls from 'node:tls'
import {X509Certificate} from 'node:crypto'
const HOST='127.0.0.1', WIRE='janus.ipc/1', ALPN='janus-loop/1'
const REQ=1024**2, RES=8*REQ, WAIT=5000, IDLE=30000
const common={minVersion:'TLSv1.3',maxVersion:'TLSv1.3',ALPNProtocols:[ALPN],rejectUnauthorized:true}
const ops=new Map(Object.entries({state:[0],history:[0],inspect:[1],review:[2,3],resume:[0],approveKeyed:[3],undoKeyed:[3]}))
const roles=new Map([['observer',[]],['planner',['review','resume']],['decider',['approveKeyed','undoKeyed']]])
const reading=new Set(['state','history','inspect'])
function check(v,msg){if(!v)throw Error(msg)}
function credential({ca,key,cert}){
  for(const x of [ca,key,cert])check(Buffer.isBuffer(x)&&x.length,'expected explicit PEM buffers')
  return {...common,ca,key,cert}
}
function encode(x,max){
  const b=Buffer.from(JSON.stringify(x,(_,v)=>{
    if(typeof v==='number')check(Number.isSafeInteger(v),'use safe integers')
    return v
  })+'\n')
  check(b.length<=max,'frame too large')
  return b
}
// One request at a time. Bound partial frame bytes and total assembly time.
function frameReader(s,max,deliver){
  let parts=[],size=0,deadline
  const decoder=new TextDecoder('utf-8',{fatal:true})
  s.once('close',()=>clearTimeout(deadline))
  s.on('data',buf=>{
    try{
      if(!size)deadline=setTimeout(()=>s.destroy(),WAIT)
      const end=buf.indexOf(10)
      size+=buf.length
      check(size<=max&&(end<0||end===buf.length-1),'invalid frame')
      parts.push(buf)
      if(end<0)return
      clearTimeout(deadline)
      const value=JSON.parse(decoder.decode(Buffer.concat(parts,size)))
      parts=[];size=0
      deliver(value)
    }catch{s.destroy()}
  })
}
function leaf(cert){return new X509Certificate(cert).fingerprint256}
export async function serve(provider,identity,enrolled){
  const owner=provider.owner, roster=new Map()
  check(typeof owner==='string'&&owner.length,'owner required')
  for(const {cert,role}of enrolled){
    const mark=leaf(cert)
    check(roles.has(role)&&!roster.has(mark),'invalid enrollment')
    roster.set(mark,role)
  }
  check(roster.size>0&&roster.size<=32,'enroll 1–32 clients')
  const open=new Set(),running=new Set()
  let closing=false
  const server=tls.createServer({...credential(identity),requestCert:true,handshakeTimeout:WAIT},s=>{
    const role=roster.get(s.getPeerCertificate().fingerprint256)
    if(closing||!s.authorized||!role||s.alpnProtocol!==ALPN||s.remoteAddress!==HOST)return s.destroy()
    let seq=0,busy=false
    s.on('error',()=>s.destroy())
    s.setNoDelay(true);s.setTimeout(IDLE,()=>s.destroy())
    s.write(encode({protocol:WIRE,owner},RES))
    frameReader(s,REQ,q=>{
      check(!closing&&!busy&&q.owner===owner&&q.protocol===WIRE&&q.seq===seq+1,'bad session')
      check(Array.isArray(q.args)&&ops.get(q.op)?.includes(q.args.length),'unsupported request')
      busy=true
      const header={protocol:WIRE,owner,seq:++seq}
      const job=(async()=>{
        if(provider.owner!==owner)return s.destroy()
        if(!reading.has(q.op)&&!roles.get(role).includes(q.op)){
          s.write(encode({...header,error:'role denied before dispatch'},RES))
          return
        }
        // A thrown write may already be durable. Drop the reply and rely on receipt inspection.
        const result=await provider[q.op](...q.args)
        if(result===undefined||provider.owner!==owner)return s.destroy()
        if(!s.destroyed)s.write(encode({...header,result},RES))
      })().catch(()=>s.destroy())
      running.add(job)
      job.finally(()=>{busy=false;running.delete(job)})
    })
  })
  server.maxConnections=16
  server.on('connection',raw=>{open.add(raw);raw.once('close',()=>open.delete(raw))})
  server.on('tlsClientError',(_,s)=>s.destroy())
  await new Promise((ok,bad)=>{server.once('error',bad);server.listen({host:HOST,port:0,backlog:16},ok)})
  const {address,port}=server.address()
  return Object.freeze({address,port,owner,async close(){
    closing=true
    const stopped=new Promise(done=>server.close(done))
    for(const s of open)s.destroy()
    await stopped
    await Promise.allSettled([...running])
  }})
}

export async function connect(port,owner,identity,serverCert){
  check(Number.isInteger(port)&&port>0&&port<65536&&typeof owner==='string'&&owner,'expected port and saved owner')
  const mark=leaf(serverCert)
  const socket=tls.connect({...credential(identity),host:HOST,port,
    checkServerIdentity(_,cert){
      return tls.checkServerIdentity(HOST,cert)||(cert.fingerprint256===mark?undefined:Error('unrecognized server'))
    }})
  socket.setNoDelay(true)
  let seq=0,wait,closed=false
  const ended=new Promise(resolve=>socket.once('close',resolve))
  function retire(){
    closed=true
    if(wait){
      const current=wait;wait=null;clearTimeout(current.timer)
      const e=Error(seq?'reply unavailable, inspect the original decision':'service identity, enrollment or connection failed')
      e.code=seq?'JANUS_REPLY_UNAVAILABLE':'JANUS_ATTACH_FAILED'
      current.reject(e)
    }
    socket.destroy()
  }
  function receive(bytes){
    return new Promise((resolve,reject)=>{
      wait={resolve,reject,timer:setTimeout(retire,WAIT)}
      if(bytes)try{socket.write(bytes)}catch{retire()}
    })
  }
  socket.on('close',retire);socket.on('error',retire)
  frameReader(socket,RES,msg=>{
    if(!wait||!socket.authorized||socket.alpnProtocol!==ALPN||msg.protocol!==WIRE||msg.owner!==owner||
      (seq===0?Object.hasOwn(msg,'seq'):msg.seq!==seq||Object.hasOwn(msg,'result')===Object.hasOwn(msg,'error')))return retire()
    const w=wait;wait=null;clearTimeout(w.timer)
    if(Object.hasOwn(msg,'error'))w.reject(Error(msg.error))
    else w.resolve(msg.result)
  })
  try{await receive()}catch(e){retire();throw e}
  const session={owner,protocol:WIRE,async close(){retire();await ended}}
  for(const [op,arity]of ops)session[op]=async(...args)=>{
    check(!closed&&!wait,'session closed or busy')
    check(arity.includes(args.length),'wrong arity')
    const body=encode({protocol:WIRE,owner,seq:seq+1,op,args},REQ)
    seq++
    return receive(body)
  }
  session.recover=async(id,action,key)=>{
    check(['adopt','undo'].includes(action)&&typeof key==='string'&&key,'expected action and key')
    const h=await session.inspect(id)
    check(h.id===id&&h.owner===owner&&h.requests?.[action]===key&&h[action]&&
      (action!=='undo'||h.undo.parent===h.adopt.id),'unresolved receipt')
    return h[action]
  }
  return Object.freeze(session)
}

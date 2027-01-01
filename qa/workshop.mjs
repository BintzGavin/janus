import {DatabaseSync} from 'node:sqlite'
import {createServer} from 'node:http'
import {asyncDocumentSession,fetchDocumentStore,sqliteTableProjectionStore,handleStorageFrame} from '../sdk/janus_compose.mjs'
const [mode,arg,owner='',...args]=process.argv.slice(2)
const auth='Bearer fixture-workshop-only'
const config={resource:'workshop-north',revision:{table:'workshops',keyColumn:'id',key:'north',column:'rev'},collections:{
 bookings:{table:'bookings',scopeColumn:'workshop',scopeValue:'north',keyColumn:'id',fields:['id','seats','priority','assigned','label'],writable:['assigned']},
 sessions:{table:'sessions',scopeColumn:'workshop',scopeValue:'north',keyColumn:'id',fields:['id','capacity'],writable:[]}}}
const plan={schema:'compose.json/1',write:'bookings',metric:'priority',order:'max',score:'export default s=>({priority:s.bookings.reduce((n,b)=>n+(b.assigned?b.priority:0),0)})',
 policies:{first:'export default s=>s.bookings.map(b=>({...b,assigned:b.id==="A"&&b.seats<=s.sessions[0].capacity?s.sessions[0].id:null}))',second:'export default s=>s.bookings.map(b=>({...b,assigned:b.id==="B"&&b.seats<=s.sessions[0].capacity?s.sessions[0].id:null}))'},routes:[['first'],['second']]}
if(mode!=='serve'){
 const store=fetchDocumentStore(arg,{headers:{authorization:auth}})
 const s=await asyncDocumentSession(store,mode==='init'?{create:true}:{owner})
 try{console.log(JSON.stringify(mode==='init'?{owner:s.owner}:mode==='compare'?await s.compare(plan):await s[mode](...args.map(JSON.parse))))}finally{s.close()}
}else{
 const db=new DatabaseSync(arg);db.exec('PRAGMA busy_timeout=5000;PRAGMA synchronous=FULL')
 const store=sqliteTableProjectionStore(db,config)
 let sink=0
 const server=createServer(async(req,res)=>{
  if(req.url==='/sink'){sink++;res.writeHead(200,{'content-type':'application/x-ndjson'});return res.end('{"result":true}\n')}
  if(req.url==='/count'){res.writeHead(200,{'content-type':'application/x-ndjson'});return res.end(JSON.stringify({result:{state:{revision:0,sink}}})+'\n')}
  if(req.headers.authorization!==auth||req.method!=='POST'){res.writeHead(401);return res.end()}
  const mode=req.url.slice(1)
  if(mode==='redirect'){res.writeHead(307,{location:'/sink'});return res.end()}
  let size=0;const chunks=[];try{
   for await(const buf of req){size+=buf.length;if(size>8*1024*1024)throw Error('cap');chunks.push(buf)}
   if(mode==='slow-headers'){setTimeout(()=>{if(!res.destroyed)res.end()},10000).unref();return}
   if(mode==='slow-body'){res.writeHead(200,{'content-type':'application/x-ndjson'});res.write('{"result":');return}
   if(mode==='trickle'){res.writeHead(200,{'content-type':'application/x-ndjson'});const t=setInterval(()=>res.write(' '),30);res.on('close',()=>clearInterval(t));return}
   if(mode==='over'){res.writeHead(200,{'content-type':'application/x-ndjson'});return res.end(Buffer.alloc(8*1024*1024+1,120))}
   if(mode==='encoded'){res.writeHead(200,{'content-type':'application/x-ndjson','content-encoding':'gzip'});return res.end('not identity')}
   if(mode==='duplicate'){res.writeHead(200,{'content-type':'application/x-ndjson'});return res.end('{"result":false,"result":true}\n')}
   let committed=false
   const reply=await handleStorageFrame(Buffer.concat(chunks,size),{
    async read(){const pair=await store.read();if(pair.meta===undefined){const{meta,...unenrolled}=pair;return unenrolled}return pair},
    async commit(p,n){
     if(mode==='before')db.exec("CREATE TEMP TRIGGER fault BEFORE UPDATE OF assigned ON bookings BEGIN INSERT INTO audit VALUES('fault'); SELECT RAISE(ABORT,'fault'); END")
     try{const ok=await store.commit(p,n);committed=ok;return ok}finally{if(mode==='before')db.exec('DROP TRIGGER fault')}
    }})
   if(committed&&mode==='lost')return req.socket.destroy()
   if(committed&&mode==='pause'){res.writeHead(200,{'content-type':'application/x-ndjson'});res.write('{"result":');return}
   res.writeHead(200,{'content-type':'application/x-ndjson'});res.end(reply)
  }catch{if(!res.headersSent)res.writeHead(500);res.end()}
 })
 server.listen(0,'127.0.0.1',()=>console.log('http://127.0.0.1:'+server.address().port))
 process.on('SIGTERM',()=>{server.closeAllConnections();server.close(()=>{db.close();process.exit(0)})})
}

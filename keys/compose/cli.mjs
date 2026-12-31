import {driver,open} from './compose.mjs'
import {seed} from './remit/ledger.mjs'
import {resolve} from 'node:path'
import fs from 'node:fs'
import {need} from '../../sdk/compose_engine.mjs'
const help=`janus compose keys demo NEW_DIR
janus compose keys init PROJECT_FILE LEVEL_DIRECTORY PLAN
janus compose keys compare PROJECT_FILE [PREVIOUS_ID]
janus compose keys diff PROJECT_FILE ID INDEX
janus compose keys approve PROJECT_FILE ID INDEX REQUEST
janus compose keys recover PROJECT_FILE ID adopt|undo REQUEST
janus compose keys undo PROJECT_FILE ID NEW_REQUEST ADOPTION_REQUEST
janus compose keys history PROJECT_FILE
janus compose keys replay PROJECT_FILE ID
janus compose keys export PROJECT_FILE ID`
async function main(){
  const [op,file,a,b,c,...extra]=process.argv.slice(2)
  if(!op||op==='help')return console.log(help)
  const args=process.argv.slice(3)
  const counts={demo:[1],init:[3],compare:[1,2],diff:[3],approve:[4],recover:[4],undo:[4],history:[1],replay:[2],export:[2]}
  need(Object.hasOwn(counts,op)&&counts[op].includes(args.length),help)
  const d=driver(process.env.CLASSIC_LEVEL)
  const demo=op==='demo',create=demo||op==='init'
  if(demo){
    fs.mkdirSync(file,{mode:0o700})
    fs.cpSync(new URL("./remit/",import.meta.url),resolve(file,"policies"),{recursive:true,errorOnExist:true,force:false})
  }
  const project=demo?resolve(file,'project.json'):file
  if(create)need(!fs.existsSync(project),'use a new descriptor')
  const spec=create?{path:demo?resolve(file,'ledger'):fs.realpathSync(a),manifest:fs.realpathSync(demo?resolve(file,"policies/plan.json"):b)}:JSON.parse(fs.readFileSync(project))
  need(create||spec.owner,'pin original owner')
  const db=new d.ClassicLevel(spec.path,{valueEncoding:'json',createIfMissing:demo,errorIfExists:demo})
  await db.open()
  let s
  try{
    if(demo)await seed(db)
    s=await open(db,{driver:d,manifest:spec.manifest,owner:spec.owner,create})
    if(create){
      fs.writeFileSync(project,JSON.stringify({...spec,owner:s.owner})+'\n',{flag:'wx',flush:true,mode:0o600})
      if(!demo)return {owner:s.owner}
    }
    switch(op){
      case 'demo':case 'compare':{
        const r=await s.compare({reuse:a})
        const columns=['index','strategy','value','eligible','excess','sameAs']
        const bundle=await s.evidence(r.id)
        const {metric,order,maximum}=bundle.spec
        const rows=r.quotes.map((q,i)=>{
          const j=r.quotes.findIndex(x=>x.effect===q.effect)
          return [i,q.strategy,q[metric],q.ok,q.excess,j<i?j:null]
        })
        return {project,id:r.id,pin:r.pin,revision:r.revision,metric,order,maximum,columns,rows,winner:r.winner,touched:r.touched,reused:r.reused}
      }
      case 'history':return await s.history()
      case 'diff':need(/^\d+$/.test(b),'integer index');return await s.diff(a,+b)
      case 'export':return await s.evidence(a)
      case 'approve':need(/^\d+$/.test(b),'integer index');return await s.approve(a,+b,c)
      case 'recover':case 'undo':return await s[op](a,b,c)
      case 'replay':return {pin:await s.replay(a),matches:true}
    }
  }finally{await s?.close();await db.close()}
}
try{process.umask(0o077);const r=await main();if(r)console.log(JSON.stringify(r))}
catch(e){console.error(e.message);process.exitCode=1}

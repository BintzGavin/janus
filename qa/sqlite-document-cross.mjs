import {DatabaseSync} from 'node:sqlite'
import {bindSqliteDocument} from '../sdk/janus.mjs'
const [file,id,op,...args]=process.argv.slice(2)
const db=new DatabaseSync(file)
const app={
 view:s=>({revision:s.revision,stock:s.stock,notes:s.notes}),
 quote:(s,x)=>({ok:Number.isSafeInteger(x.units)&&x.units>0&&x.units<=s.stock,ship:x.units,remaining:s.stock-x.units}),
 apply:(s,x)=>{s.previous=s.stock;s.stock-=x.units;s.revision++},
 undo:s=>{s.stock=s.previous;delete s.previous;s.revision++}
}
try{
 const s=await bindSqliteDocument(db,app,{table:'documents',id,contract:'inventory/1',create:op==='init'})
 const output=op==='init'?{owner:s.owner,state:s.state()}:
   s[op](...args.map(x=>JSON.parse(x)))
 if(op==='approveKeyed'&&args.includes('"lost-child"'))process.exit(17)
 console.log(JSON.stringify(output));s.close()
}finally{db.close()}

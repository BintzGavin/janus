// Only used for an explicit migration, inside the Python owner's SQLite writer reservation.
import {DatabaseSync} from 'node:sqlite'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const root=process.argv[2]
const db=new DatabaseSync(resolve(root,'app.db'),{readOnly:true})
try{
 const app=await import(pathToFileURL(resolve(root,'app.mjs')).href)
 console.log(JSON.stringify(app.view(db)))
}finally{db.close()}

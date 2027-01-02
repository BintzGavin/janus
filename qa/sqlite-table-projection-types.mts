import {sqliteTableProjectionStore,asyncDocumentSession} from '@swirlcreative/janus/compose'
import type {SQLiteDocumentConnection} from '@swirlcreative/janus'
declare const db:SQLiteDocumentConnection
const store=sqliteTableProjectionStore(db,{resource:'warehouse-west',revision:{table:'warehouses',keyColumn:'id',key:'west',column:'rev'},collections:{inventory:{table:'bins',scopeColumn:'warehouse',scopeValue:'west',keyColumn:'sku',fields:['sku','available','reserved'],writable:['reserved']},context:{table:'techs',scopeColumn:'warehouse',scopeValue:'west',keyColumn:'id',fields:['id','capacity'],writable:[]}}})
const state=(await store.read()).state
const stock: string|number|null=state.inventory[0].available
const cap:string|number|null=state.context[0].capacity
const s=await asyncDocumentSession(store,{create:true})
void s;void stock;void cap
// @ts-expect-error unknown projected field
state.inventory[0].missing
// @ts-expect-error unknown collection
state.other

const owned=sqliteTableProjectionStore(db,{resource:'dispatch',revision:{table:'depots',keyColumn:'id',key:'west',column:'rev'},collections:{jobs:{table:'jobs',scopeColumn:'depot',scopeValue:'west',keyColumn:'id',fields:['id','assigned'],writable:['assigned'],membership:'owned'}}})
const assigned:string|number|null=(await owned.read()).state.jobs[0].assigned
void assigned
// @ts-expect-error arbitrary membership policy is not supported
sqliteTableProjectionStore(db,{resource:'dispatch',revision:{table:'depots',keyColumn:'id',key:'west',column:'rev'},collections:{jobs:{table:'jobs',scopeColumn:'depot',scopeValue:'west',keyColumn:'id',fields:['id'],writable:[],membership:'anything'}}})
// @ts-expect-error view membership is never owned
sqliteTableProjectionStore(db,{resource:'dispatch',revision:{table:'depots',keyColumn:'id',key:'west',column:'rev'},collections:{jobs:{view:'jobs_view',scopeColumn:'depot',scopeValue:'west',keyColumn:'id',fields:['id'],writable:[],membership:'owned'}}})

const grouped=sqliteTableProjectionStore(db,{resource:'rota',revision:{table:'teams',keyColumn:'id',key:'north',column:'rev'},collections:{
 shifts:{table:'shifts',scopeColumn:'team',scopeValue:'north',keyColumn:'id',fields:['id','worker'],writable:['worker']},
 reservations:{table:'reservations',scopeColumn:'team',scopeValue:'north',keyColumn:'id',fields:['id','minutes'],writable:['minutes']},
 staff:{table:'staff',scopeColumn:'team',scopeValue:'north',keyColumn:'id',fields:['id','capacity'],writable:[]}
},groups:{schedule:['shifts','reservations']}})
const gs=(await grouped.read()).state
const worker:string|number|null=gs.schedule.shifts[0].worker
const capacity:string|number|null=gs.staff[0].capacity
void worker;void capacity
// @ts-expect-error grouped members are not top-level fields
gs.shifts
// @ts-expect-error only selected members belong to schedule
gs.schedule.staff
// @ts-expect-error unknown field inside grouped collection
gs.schedule.reservations[0].missing
const groupSession=await asyncDocumentSession(grouped,{create:true})
await groupSession.compare({schema:'compose.json/1',write:'schedule',metric:'covered',order:'max',score:'export default ()=>({covered:1})',drafts:{choice:{shifts:[{id:1,worker:'A'}],reservations:[{id:'A',minutes:60}]}}})
// @ts-expect-error cannot write the grouped former top-level field
await groupSession.compare({schema:'compose.json/1',write:'shifts',metric:'covered',order:'max',score:'export default ()=>({covered:1})',drafts:{choice:[]}})

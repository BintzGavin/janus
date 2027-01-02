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

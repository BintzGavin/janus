import { sqliteTableProjectionStore } from '@swirlcreative/janus/compose'
import type { SQLiteDocumentConnection } from '@swirlcreative/janus'
declare const db:SQLiteDocumentConnection
const revision={table:'workshops',keyColumn:'id',key:'north',column:'revision'}
const context={view:'available_bays',scopeColumn:'workshop',scopeValue:'north',keyColumn:'id',fields:['id','capacity','cert'],writable:[]} as const
const s=sqliteTableProjectionStore(db,{resource:'north-service',revision,collections:{available:context,repairs:{table:'repairs',scopeColumn:'workshop',scopeValue:'north',keyColumn:'id',fields:['id','bay'],writable:['bay']}}})
const p=await s.read()
const cap:string|number|null=p.state.available[0].capacity
const bay:string|number|null=p.state.repairs[0].bay
// @ts-expect-error view collections never have writable fields
sqliteTableProjectionStore(db,{resource:'wrong',revision,collections:{available:{...context,writable:['capacity']}}})
// @ts-expect-error view and table selectors are mutually exclusive
sqliteTableProjectionStore(db,{resource:'wrong',revision,collections:{available:{...context,table:'bays'}}})
// @ts-expect-error state keys follow projected fields
p.state.available[0].unknown
void cap;void bay

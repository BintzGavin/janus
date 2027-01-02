import {DecisionJournal} from '@swirlcreative/janus/intents'
import type {JournalConnection} from '@swirlcreative/janus/intents'
import type {AsyncComposeSession} from '@swirlcreative/janus/compose'
declare const db:JournalConnection
declare const c:AsyncComposeSession
const j=new DecisionJournal(db)
const h=await c.inspect('review-id')
const a=j.recordComposeAdoption('resource',h,1)
const pin:string=a.target.pin
const prior=j.get(a.id)
if(prior.target.schema==='janus.compose-intent/1') {const resource:string=prior.target.resource;void resource}
const confirmed=await j.dispatchCompose(a.id,'resource',c)
const recovered=await j.reconcileCompose(a.id,'resource',c)
const registered=j.recordAdoption({schema:'janus.target/1',owner:'original',project:'/p'},'review',0)
const path:string=registered.target.project
void pin;void confirmed;void recovered;void path
// @ts-expect-error a raw review ID cannot act as inspected evidence
j.recordComposeAdoption('resource','review-id',1)
// @ts-expect-error explicit numeric selection required
j.recordComposeAdoption('resource',h,'winner')
// @ts-expect-error registered-project method cannot accept Compose target
j.recordAdoption(a.target,'review',0)
// @ts-expect-error cannot dispatch against owner text only
j.dispatchCompose(a.id,'resource','owner')

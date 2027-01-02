import { DecisionJournal } from '@swirlcreative/janus/intents'
import type { Intent,RegisteredTarget,JournalConnection } from '@swirlcreative/janus/intents'
import { version } from '@swirlcreative/janus'
import type { SQLiteDocumentConnection } from '@swirlcreative/janus'
import {
  memorySession, session, documentSession, sqliteDocumentSession, asyncDocumentSession
} from '@swirlcreative/janus/compose'
import type {
  AdoptReceipt, UndoReceipt, ComposeSession, AsyncComposeSession, DocumentPair,
  DocumentStorage, AsyncDocumentStorage, Evidence, Review, ExtendedReview,
  ArchivedReview, Receipt, History, InlinePlan, DraftPlan, ExtensionRequest
} from '@swirlcreative/janus/compose'

interface SourceState { revision: number; stock: number; tag: string }
interface RecipientState { revision: number; stock: number; site: string }
type Metric = 'remaining' | 'cost'
type SourceSession = ComposeSession<SourceState, Metric, 'stock'>
type RecipientSession = ComposeSession<RecipientState, Metric, 'stock'>
type AsyncRecipientSession = AsyncComposeSession<RecipientState, Metric, 'stock'>
type Pair = DocumentPair<RecipientState> & { epoch: number }
function must(ok: unknown, message: string): asserts ok {
  if (!ok) throw new Error(message)
}

export async function exercise(
  plan: string, file: string, db: SQLiteDocumentConnection, removeSources: () => void
): Promise<void> {
  must(version === '0.2.0-rc.16', 'root package export')
  const initial: SourceState = { revision: 0, stock: 10, tag: 'source' }
  const target: RecipientState = { revision: 4, stock: 20, site: 'warehouse' }
  const source: SourceSession = memorySession<SourceState, Metric, 'stock'>(initial)
  const base: Review<Metric> = await source.compare(plan, { reuse: false })
  must(base.winner === 1, 'comparison winner')
  const inlinePlan: InlinePlan<Metric, 'stock'> = {
    schema: 'compose.json/1', write: 'stock', metric: 'remaining', order: 'min',
    score: 'export default s=>({remaining:s.stock,cost:20-s.stock})',
    policies: { reduce: 'export default s=>s.stock-3' }
  }
  const drafts: DraftPlan<Metric, 'stock', number> = {
    schema:'compose.json/1',write:'stock',metric:'remaining',order:'min',
    score:inlinePlan.score,drafts:{small:7,large:4}
  }
  const draftReview=await source.compare(drafts)
  must(draftReview.quotes.length===3 && draftReview.winner===2, 'typed direct drafts')
  must(source.evidence(draftReview.id).variants[1].draft===7,'typed data-only draft')
  if(false){
    // @ts-expect-error State field requires a numeric draft.
    await source.compare({...drafts,drafts:{bad:'wrong'}})
    // @ts-expect-error Data and executable policy forms cannot mix.
    await source.compare({...drafts,policies:{bad:'export default ()=>1'}})
    // @ts-expect-error Exact data proposals have no composition routes.
    await source.compare({...drafts,routes:[['small']]})
  }
  const direct = await source.compare(inlinePlan)
  must(direct.pin === base.pin, 'exact inline and file plan evidence parity')
  const extended: ExtendedReview<Metric> = await source.extend(base.id, base.winner, [['reduce']])
  const evidence: Evidence<SourceState, Metric, 'stock'> = source.evidence(extended.id)
  const oldStock: number = evidence.variants[2].draft
  must(oldStock === 4 && evidence.spec.extension?.review === base.id, 'source extension')
  must((await source.replay(extended.id)).matches, 'source replay')
  removeSources()
  source.close()

  let pair: Pair = { state: target, epoch: 0 }
  const storage: DocumentStorage<RecipientState, Pair> = {
    read: () => structuredClone(pair),
    commit(prior, next) {
      if (prior.epoch !== pair.epoch) return false
      pair = { ...structuredClone(next), epoch: prior.epoch + 1 }
      return true
    }
  }
  let asyncPair: Pair = { state: target, epoch: 0 }
  const asyncStorage: AsyncDocumentStorage<RecipientState, Pair> = {
    async read() { await Promise.resolve(); return structuredClone(asyncPair) },
    async commit(prior, next) {
      await Promise.resolve()
      if (prior.epoch !== asyncPair.epoch) return false
      asyncPair = { ...structuredClone(next), epoch: prior.epoch + 1 }
      return true
    }
  }
  const syncSessions: RecipientSession[] = [
    memorySession<RecipientState, Metric, 'stock'>(target),
    await session<RecipientState, Metric, 'stock'>(file, { create: true }),
    sqliteDocumentSession<RecipientState, Metric, 'stock'>(db, { table: 'documents', id: 'stock', create: true }),
    documentSession<RecipientState, Metric, 'stock', Pair>(storage, { create: true })
  ]
  const asyncSession: AsyncRecipientSession = await asyncDocumentSession<RecipientState, Metric, 'stock', Pair>(asyncStorage, { create: true })
  const syncState: RecipientState = syncSessions[0].state()
  const asyncStatePromise: Promise<RecipientState> = asyncSession.state()
  must(syncState.stock === (await asyncStatePromise).stock, 'sync and async state types')
  const asyncOwner: string = asyncSession.owner
  const syncOwner: string = syncSessions[0].owner
  must(asyncOwner !== syncOwner, 'independent owners')
  let commonPin: string | undefined
  for (const recipient of [...syncSessions, asyncSession]) {
    const review: ArchivedReview<Metric> = await recipient.compareArchived(evidence, {
      expectedPin: extended.pin,
      compatible(old, current) {
        const from: string = old.tag
        const to: string = current.site
        return from === 'source' && to === 'warehouse' && current.stock >= 6
      }
    })
    must(review.sourcePin === extended.pin && review.id !== extended.id, 'portable provenance')
    must((await recipient.state()).stock === 20 && review.revision === 4, 'recipient not mutated')
    commonPin ??= review.pin
    must(review.pin === commonPin, 'recipient comparison pins agree')
    const best = (await recipient.evidence(review.id)).variants[2]
    must(best.draft === 14 && best.metrics.remaining === 14 && best.metrics.cost === 6, 'fresh outcomes')
    const frontier = await recipient.frontier(review.id, { remaining: 'min', cost: 'min' })
    must(frontier.frontier.includes(0) && frontier.frontier.includes(2), 'saved frontier')
    const adopt: AdoptReceipt<RecipientState, Metric> = await recipient.approve(review.id, 2, 'choose')
    const recovered: AdoptReceipt<RecipientState, Metric> = await recipient.recover(review.id, 'adopt', 'choose')
    must(adopt.id === recovered.id && adopt.state.stock === 14 && adopt.quote.remaining === 14, 'adopt receipt')
    const reversed: UndoReceipt<RecipientState> = await recipient.undo(review.id, 'reverse', 'choose')
    const undoAgain: UndoReceipt<RecipientState> = await recipient.recover(review.id, 'undo', 'reverse')
    must(reversed.parent === adopt.id && reversed.state.stock === 20 && undoAgain.id === reversed.id, 'undo receipt')
    for (const action of ['adopt', 'undo'] as const) {
      const either: Receipt<RecipientState, Metric> = await recipient.recover(review.id, action, action === 'adopt' ? 'choose' : 'reverse')
      must(either.state.revision === (action === 'adopt' ? 5 : 6), 'union recovery')
    }
    must((await recipient.replay(review.id)).matches, 'portable replay')
    const history: History<Metric>[] = await recipient.history()
    must(history[0].status === 'reversed', 'history status')
    const revised: RecipientState = await recipient.update(draft => { draft.revision++; draft.site = 'other' })
    must(revised.revision === 7 && revised.site === 'other', 'application edit')
    const inlineReview = await recipient.compare(inlinePlan)
    const inlineExtension: ExtensionRequest = {
      routes: [['reserve']], policySources: { reserve: 'export default s=>s.stock-1' }
    }
    const extendedInline = await recipient.extend(inlineReview.id, 1, inlineExtension)
    must((await recipient.evidence(extendedInline.id)).variants[2].draft === 16, 'direct extension after deleting all module files')
    must(extendedInline.extension.pin === inlineReview.pin && (await recipient.replay(extendedInline.id)).matches, 'direct extension replay and source pin')
    const closed: void = recipient.close()
    void closed
  }
  const reopened = await asyncDocumentSession<RecipientState, Metric, 'stock', Pair>(asyncStorage, { owner: asyncOwner })
  must((await reopened.state()).revision === 7, 'async original-owner reopen')
  reopened.close()
  const inferred = memorySession({ revision: 0, stock: 7, site: 'east' })
  const site: string = inferred.state().site
  must(site === 'east', 'inferred state')
  inferred.close()
}
// Never call. Strict TypeScript requires every expect-error line to fail.
function negativeChecks(
  s: RecipientSession, a: AsyncRecipientSession, evidence: Evidence<SourceState, Metric, 'stock'>,
  store: DocumentStorage<RecipientState, Pair>, asyncStore: AsyncDocumentStorage<RecipientState, Pair>, db: SQLiteDocumentConnection
): void {
  // @ts-expect-error revision must be a number
  memorySession({ revision: '0', stock: 3 })
  // @ts-expect-error _janus is reserved metadata
  memorySession({ revision: 0, _janus: {} })
  // @ts-expect-error writable field cannot be revision
  memorySession<RecipientState, Metric, 'revision'>({ revision: 0, stock: 3, site: 'east' })
  // @ts-expect-error create and existing owner mutually exclusive
  session<RecipientState>('file', { create: true, owner: 'old' })
  // @ts-expect-error existing owner required to reopen
  sqliteDocumentSession(db, { table: 'documents', id: 'stock' })
  // @ts-expect-error synchronous CAS must return boolean
  documentSession<RecipientState, Metric, 'stock', Pair>({ read: store.read, commit: async () => true }, { create: true })
  // @ts-expect-error read must be synchronous
  documentSession<RecipientState, Metric, 'stock', Pair>({ read: async () => store.read(), commit: store.commit }, { create: true })
  // @ts-expect-error asynchronous storage incompatible with synchronous provider
  documentSession<RecipientState, Metric, 'stock', Pair>(asyncStore, { create: true })
  // @ts-expect-error async CAS must resolve boolean
  asyncDocumentSession<RecipientState, Metric, 'stock', Pair>({ read: asyncStore.read, commit: async () => 'ok' }, { create: true })
  // @ts-expect-error async read must resolve application snapshot
  asyncDocumentSession<RecipientState, Metric, 'stock', Pair>({ read: async () => 1, commit: asyncStore.commit }, { create: true })
  // @ts-expect-error async owner options required
  asyncDocumentSession(asyncStore)
  // @ts-expect-error archived comparisons require independent pin
  s.compareArchived(evidence, { compatible: () => true })
  // @ts-expect-error compatibility must be synchronous
  a.compareArchived(evidence, { expectedPin: 'pin', compatible: async () => true })
  // @ts-expect-error invalid frontier metric
  s.frontier('id', { bogus: 'min' })
  // @ts-expect-error invalid frontier direction
  a.frontier('id', { cost: 'cheap' })
  // @ts-expect-error extension policies are source file paths
  s.extend('id', 1, { routes: [['new']], policies: { new: 4 } })
  // @ts-expect-error explicit approval key required
  a.approve('id', 1)
  // @ts-expect-error reversal needs parent request key
  a.undo('id', 'undo')
  // @ts-expect-error only adoption and reversal supported
  s.recover('id', 'resume', 'key')
  // @ts-expect-error undo receipt not adoption receipt
  const bad: AdoptReceipt<RecipientState, Metric> = s.recover('id', 'undo', 'key')
  // @ts-expect-error selected stock draft a number, not string
  const draft: string = s.evidence('id').variants[1].draft
  // @ts-expect-error metrics numeric, not strings
  const cost: string = s.evidence('id').variants[1].metrics.cost
  // @ts-expect-error no unrelated property
  s.state().quantity
  // @ts-expect-error async state must be awaited
  const state: RecipientState = a.state()
  // @ts-expect-error synchronous state not a promise
  const promise: Promise<RecipientState> = s.state()
  // @ts-expect-error async receipt must be awaited
  const raw: AdoptReceipt<RecipientState, Metric> = a.approve('id', 1, 'key')
  // @ts-expect-error async evidence must be awaited
  a.evidence('id').variants
  // @ts-expect-error async reversal returns promise
  a.undo('id', 'undo', 'key').parent
  // @ts-expect-error close remains synchronous
  const closing: Promise<void> = a.close()
  // @ts-expect-error cannot interchange sync/async sessions
  const wrongSession: RecipientSession = a
  const typedPlan: InlinePlan<Metric, 'stock'> = {
    schema:'compose.json/1',write:'stock',metric:'remaining',order:'min',score:'module text',policies:{reduce:'module text'}
  }
  void s.compare(typedPlan)
  void a.compare(typedPlan)
  // compile-only legacy extension source paths still accepted
  void s.extend('id',1,{routes:[['old']],policies:{old:'/file.mjs'}})
  // @ts-expect-error an inline plan must use the typed writable field
  s.compare({...typedPlan,write:'revision'})
  // @ts-expect-error inline plan metrics must be declared metric names
  a.compare({...typedPlan,metric:'bogus'})
  // @ts-expect-error inline plan order is limited to min/max
  s.compare({...typedPlan,order:'small'})
  // @ts-expect-error module text is a string, not a callable policy
  a.compare({...typedPlan,score:()=>1})
  // @ts-expect-error source map values must be complete strings
  s.compare({...typedPlan,policies:{broken:42}})
  // @ts-expect-error inline limits must use a declared metric
  a.compare({...typedPlan,maximum:{unrelated:1}})
  // @ts-expect-error inline extension sources and file paths are mutually exclusive
  s.extend('id',1,{routes:[['x']],policies:{x:'file.mjs'},policySources:{x:'source'}})
  // @ts-expect-error inline extension source values must be strings
  a.extend('id',1,{routes:[['x']],policySources:{x:42}})
  // @ts-expect-error extension object must supply exactly one source map
  s.extend('id',1,{routes:[['x']]})
  void bad; void draft; void cost; void state; void promise; void raw; void closing; void wrongSession
}
void negativeChecks

// Static type controls for the installed durable Node/Python decision journal.
async function journalTypes(db: JournalConnection) {
  const j = new DecisionJournal(db, {create:true})
  const target: RegisteredTarget = {schema:'janus.target/1',owner:'test-owner',project:'/local/project'}
  const staged: Intent = j.recordAdoption(target,'a'.repeat(64),0,{key:'choice'})
  const confirmed: Intent = await j.dispatch(staged.id)
  const recovered: Intent = await j.reconcile(staged.id)
  const reversal: Intent = j.recordUndo(confirmed.id,{key:'undo'})
  // @ts-expect-error service socket is outside the registered-project journal scope
  j.recordAdoption({schema:'janus.target/1',owner:'test',socket:'/local/service'},'a',0)
  // @ts-expect-error the Node journal requires a pinned registered target, not filename
  j.recordAdoption('/local/descriptor.json','a',0)
  // @ts-expect-error index is numeric
  j.recordAdoption(target,'a','0')
  // @ts-expect-error request key is a string
  j.recordAdoption(target,'a',0,{key:1})
  void recovered; void reversal
}
void journalTypes

// Application's structural connection type retains native driver-specific methods.
import { sqliteProjectionStore } from '@swirlcreative/janus/compose'
interface ProjectionConnection extends SQLiteDocumentConnection {
  readWarehouse(): RecipientState
  writeWarehouse(next: RecipientState, prior: RecipientState): void
}
async function projectionTypes(db: ProjectionConnection) {
  const store = sqliteProjectionStore(db, {
    resource: 'west',
    readState(d) { return d.readWarehouse() },
    writeState(d, next, prior) { d.writeWarehouse(next, prior) }
  })
  const pair = await store.read()
  const stock: number = pair.state.stock
  const session = await asyncDocumentSession(store, {create:true})
  const state = await session.state()
  const site: string = state.site
  // @ts-expect-error projection state shape is retained
  const unknown: number = state.unrelated
  // @ts-expect-error asynchronous mapper prohibited
  sqliteProjectionStore(db, {resource:'west',readState:d=>d.readWarehouse(),writeState:async()=>{}})
  // @ts-expect-error non-undefined mapper return prohibited
  sqliteProjectionStore(db, {resource:'west',readState:d=>d.readWarehouse(),writeState:()=>42})
  // @ts-expect-error resource id is text
  sqliteProjectionStore(db, {resource:1,readState:d=>d.readWarehouse(),writeState:()=>{}})
  void stock;void site;void unknown
}
void projectionTypes

// Explicit archived reuse accepts only a string review identifier.
export function archivedReuseTypes(s: SourceSession, a: AsyncRecipientSession, id: string){
  const x=s.compare("plan.json",{reuseReview:id,worker:true});
  const y=a.compare("plan.json",{reuseReview:id});
  // @ts-expect-error review identifier is not a number
  void s.compare("plan.json",{reuseReview:42});
  return [x,y];
}

/** Types describe an application policy contract; they do not inspect JavaScript
 * policy source, validate JSON values, or authenticate archived evidence. */
import type { SQLiteDocumentConnection } from './janus.mjs'

export type Order = 'min' | 'max'
export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue }
export interface RevisionState {
  revision: number
  _janus?: never
}
export type DocumentState = RevisionState & Record<string, JsonValue>
export type WritableField<S> = Exclude<Extract<keyof S, string>, 'revision' | '_janus'>
export type Metrics<K extends string = string> = Record<K, number>
export type Limits<K extends string = string> = Partial<Metrics<K>>
export type Route = string[]
export type Routes = Route[]
/** Complete trusted module source text, not filenames or callbacks. */
export interface InlinePlan<K extends string = string, W extends string = string> {
  schema: 'compose.json/1'
  write: W
  metric: K
  order: Order
  score: string
  policies: Record<string, string>
  drafts?: never
  maximum?: Limits<K>
  routes?: Routes
  prefixReuse?: boolean
}
/** Data-only alternatives, scored by the application's trusted module. */
export interface DraftPlan<K extends string = string, W extends string = string, D = JsonValue> {
  schema: 'compose.json/1'
  write: W
  metric: K
  order: Order
  score: string
  drafts: Readonly<Record<string, D>>
  maximum?: Limits<K>
  policies?: never
  routes?: never
  prefixReuse?: never
}
export type ExtensionRequest =
  | Routes
  | { routes: Routes; policies: Record<string, string>; policySources?: never }
  | { routes: Routes; policySources: Record<string, string>; policies?: never }
export interface Extension {
  review: string
  pin: string
  index: number
}
export interface Execution {
  steps: number
  skippedPrefixSteps: number
  skippedWholeRouteSteps: number
  prefixBytes: number
}
export interface ComposeSpec<S extends RevisionState, K extends string, W extends WritableField<S>> {
  engine: string
  policyIdentity?: never
  node: string
  schema: 'compose.json/1'
  write: W
  metric: K
  order: Order
  maximum: Limits<K>
  names: string[]
  base: S
  score: string
  programs: Record<string, string>
  routes?: Routes
  prefixReuse?: boolean
  extension?: Extension
  portable?: { sourcePin: string }
}
/** Application-scored immutable native Python archive. The original callback
 * remains application-owned; no JavaScript source replay is available. */
export type NativePythonDraftSpec<S extends RevisionState,K extends string,W extends WritableField<S>> =
  Pick<ComposeSpec<S,K,W>,'schema'|'write'|'metric'|'order'|'maximum'|'names'|'base'> & {
    engine:'compose.native-python-drafts/1'
    policyIdentity:string
    node?:never;score?:never;programs?:never;routes?:never;prefixReuse?:never;extension?:never;portable?:never
  }
export interface Variant<K extends string, D> {
  label: string
  metrics: Metrics<K>
  draft: D
  excess: Limits<K>
  changed: boolean
  eligible: boolean
}
export interface Evidence<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>
> {
  spec: ComposeSpec<S, K, W> | NativePythonDraftSpec<S, K, W>
  scope: string
  variants: Variant<K, S[W]>[]
}
export type Quote<K extends string = string> = Metrics<K> & {
  strategy: string
  eligible: boolean
  excess: Limits<K>
  changed: boolean
  effect: string
}
export type ReviewStatus = 'prepared' | 'adopted' | 'reversed'
export interface Review<K extends string = string> {
  id: string
  pin: string
  prior: string | null
  revision: number
  status: 'prepared'
  index: null
  receipt: null
  changed: false
  delta: null
  metric: K
  order: Order
  winner: number | null
  quotes: Quote<K>[]
  maximum: Limits<K>
  reused: string[]
  execution?: Execution
}
export interface ExtendedReview<K extends string = string> extends Review<K> {
  extension: Extension
}
export interface ArchivedReview<K extends string = string> extends Review<K> {
  sourcePin: string
}
export interface History<K extends string = string> {
  id: string
  prior: string | null
  revision: number
  status: ReviewStatus
  index: number | null
  receipt: string | null
  superseded: boolean
  displayStatus: ReviewStatus | 'superseded'
  metric: K
  order: Order
  winner: number | null
  value: number | null
}
interface ReceiptBase<S extends RevisionState> {
  id: string
  /** Internal receipt key, distinct from the caller's keyed request. */
  key: string
  base: number
  state: S
}
export interface AdoptReceipt<S extends RevisionState = DocumentState, K extends string = string>
  extends ReceiptBase<S> {
  input: { pin: string; index: number }
  quote: Quote<K>
  parent: null
}
export interface UndoReceipt<S extends RevisionState = DocumentState> extends ReceiptBase<S> {
  input: null
  quote: null
  parent: string
}
export type Receipt<S extends RevisionState = DocumentState, K extends string = string> =
  AdoptReceipt<S, K> | UndoReceipt<S>
export interface Replay {
  id: string
  pin: string
  matches: true
}
export interface FrontierRow<K extends string> {
  index: number
  strategy: string
  metrics: Partial<Metrics<K>>
  considered: boolean
  adoptable: boolean
  status: 'excluded' | 'dominated' | 'frontier'
  dominatedBy: number | null
}
export interface Frontier<K extends string = string> {
  id: string
  pin: string
  revision: number
  objectives: Partial<Record<K, Order>>
  frontier: number[]
  rows: FrontierRow<K>[]
}

/** Read-only archived selected-alternative preview; not authorization or a live-state check. */
export interface PreviewChangesOptions {
  maxChanges?: number
  maxValueBytes?: number
}
export type PreviewValue =
  | {kind:'absent'}
  | {kind:'summary';bytes:number;sha256:string}
  | {kind:'value';bytes:number;sha256:string;value:JsonValue}
export type PreviewChange = (
  | {path:string;pathBytes?:never;pathSha256?:never}
  | {path:null;pathBytes:number;pathSha256:string}
) & {
  kind:'add'|'remove'|'replace'
  before:PreviewValue
  after:PreviewValue
}
export interface ChangePreview<W extends string=string> {
  scope:'archived'
  id:string
  pin:string
  index:number
  strategy:string
  eligible:boolean
  status:ReviewStatus
  revision:number
  write:W
  beforeDigest:string
  afterDigest:string
  changes:PreviewChange[]
  changesTruncated:boolean
  summarizedValues:number
  summarizedPaths:number
  complete:boolean
}

export type OwnerOptions =
  | { create: true; owner?: never; backend?: 'janus' }
  | { create?: false; owner: string; backend?: 'janus' }
/** Janus metadata is opaque to the adapter and must survive each read/write. */
export interface DocumentPair<S extends RevisionState> {
  state: S
  meta?: unknown
}
export interface DocumentReplacement<S extends RevisionState> {
  state: S
  meta: unknown
}
/** Return an isolated snapshot, including any application CAS identity.
 * Publish state AND metadata together only if the exact prior still matches. */
export interface DocumentStorage<
  S extends RevisionState,
  R extends DocumentPair<S> = DocumentPair<S>
> {
  read(): R
  commit(prior: R, next: DocumentReplacement<S>): boolean
}
/** As above, but read and CAS may await application I/O. A true result means
 * publication confirmed; false is a definitive conflict; rejection is uncertain. */
export interface AsyncDocumentStorage<
  S extends RevisionState,
  R extends DocumentPair<S> = DocumentPair<S>
> {
  read(): R | PromiseLike<R>
  commit(prior: R, next: DocumentReplacement<S>): boolean | PromiseLike<boolean>
}

interface Evaluation<S extends RevisionState, K extends string, W extends WritableField<S>> {
  compare(plan: string | InlinePlan<K, W> | DraftPlan<K, W, S[W]>, options?: { reuse?: boolean; reuseReview?: string; worker?: boolean; timeoutMs?: number }): Promise<Review<K>>
  extend(id: string, index: number, suffixes: ExtensionRequest): Promise<ExtendedReview<K>>
  /** Saved policy sources are trusted executable JavaScript. Both an independently
   * retained pin and synchronous application compatibility check are required.
   * This compares on recipient state; it transfers no approval authority. */
  compareArchived<A extends RevisionState, AW extends WritableField<A>>(
    evidence: Evidence<A, K, AW>,
    options: { expectedPin: string; compatible: (source: A, recipient: S) => boolean }
  ): Promise<ArchivedReview<K>>
  replay(id: string): Promise<Replay>
}
export interface ComposeSession<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>
> extends Evaluation<S, K, W> {
  readonly owner: string
  state(): S
  history(): History<K>[]
  close(): void
  /** A synchronous cooperating edit must increment revision exactly once.
   * Returning a promise from the callback is rejected at runtime. */
  update(edit: (draft: S) => void): S
  evidence(id: string): Evidence<S, K, W>
  previewChanges(id: string,index: number,options?: PreviewChangesOptions): ChangePreview<W>
  frontier(id: string, objectives: Partial<Record<K, Order>>): Frontier<K>
  approve(id: string, index: number, key: string): AdoptReceipt<S, K>
  undo(id: string, key: string, parentKey: string): UndoReceipt<S>
  recover(id: string, action: 'adopt', key: string): AdoptReceipt<S, K>
  recover(id: string, action: 'undo', key: string): UndoReceipt<S>
  recover(id: string, action: 'adopt' | 'undo', key: string): Receipt<S, K>
}
/** Saved owner-bound Compose inspection for explicit application handoffs. */
export interface ComposeInspection<S extends RevisionState = DocumentState,K extends string = string,W extends WritableField<S> = WritableField<S>> {
  owner:string
  id:string
  pin:string
  status:ReviewStatus
  revision:number
  metric:K
  order:Order
  winner:number|null
  index:number|null
  receipt:string|null
  inputs:Array<{pin:string;index:number;bundle?:Evidence<S,K,W>}>
  quotes:Quote<K>[]
  before:S
  bundle:Evidence<S,K,W>
  adopt:AdoptReceipt<S,K>|null
  undo:UndoReceipt<S>|null
  requests?:Partial<Record<'adopt'|'undo',string>>
}
/** Only owner and close are synchronous. One outstanding operation per handle.
 * Uncertain commit errors require original-owner reconciliation before writes. */
export interface AsyncComposeSession<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>
> extends Evaluation<S, K, W> {
  readonly owner: string
  state(): Promise<S>
  history(): Promise<History<K>[]>
  close(): void
  /** Storage may be asynchronous; the application edit remains synchronous. */
  update(edit: (draft: S) => void): Promise<S>
  inspect(id: string): Promise<ComposeInspection<S,K,W>>
  evidence(id: string): Promise<Evidence<S, K, W>>
  previewChanges(id: string,index: number,options?: PreviewChangesOptions): Promise<ChangePreview<W>>
  frontier(id: string, objectives: Partial<Record<K, Order>>): Promise<Frontier<K>>
  approve(id: string, index: number, key: string): Promise<AdoptReceipt<S, K>>
  undo(id: string, key: string, parentKey: string): Promise<UndoReceipt<S>>
  recover(id: string, action: 'adopt', key: string): Promise<AdoptReceipt<S, K>>
  recover(id: string, action: 'undo', key: string): Promise<UndoReceipt<S>>
  recover(id: string, action: 'adopt' | 'undo', key: string): Promise<Receipt<S, K>>
}

/** Metric names K and writable field W declare the caller's expected policy
 * contract. Actual plan/source modules and evidence are checked at runtime. */
export function memorySession<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>
>(initial: S): ComposeSession<S, K, W>
export function session<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>
>(file: string, options: OwnerOptions): Promise<ComposeSession<S, K, W>>
export function documentSession<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>,
  R extends DocumentPair<S> = DocumentPair<S>
>(storage: DocumentStorage<S, R>, options: OwnerOptions): ComposeSession<S, K, W>
export function sqliteDocumentSession<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>
>(db: SQLiteDocumentConnection, options: OwnerOptions & { table: string; id: string }): ComposeSession<S, K, W>
export function asyncDocumentSession<
  S extends RevisionState = DocumentState,
  K extends string = string,
  W extends WritableField<S> = WritableField<S>,
  R extends DocumentPair<S> = DocumentPair<S>
>(storage: AsyncDocumentStorage<S, R>, options: OwnerOptions): Promise<AsyncComposeSession<S, K, W>>
export function sqliteProjectionStore<S extends RevisionState,D extends SQLiteDocumentConnection>(db:D,options:{resource:string;readState:(db:D)=>S;writeState:(db:D,next:S,prior:S)=>undefined}):AsyncDocumentStorage<S,DocumentPair<S>&{resource:string;journal:string|null}>

/** Detached caller-owned workload state; the suite does not create an owner. */
export interface ScenarioCase<S extends RevisionState> { id: string; state: S }
export interface ScenarioEvidence<S extends RevisionState,K extends string,W extends WritableField<S>> {
  id:string; revision:number; basePin:string; pin:string
  evidence:Evidence<S,K,W>; quotes:Quote<K>[]
}
export interface ScenarioComparison<K extends string> {
  id:string; value:number; baseline:number; relation:'better'|'equal'|'worse'
  feasible:boolean; changed:boolean; eligible:boolean; excess:Limits<K>
}
export interface ScenarioRow<K extends string> {
  index:number; strategy:string; cases:ScenarioComparison<K>[]
  better:number; equal:number; worse:number; feasible:number; changed:number; eligible:number
  uniformlyFeasible:boolean; improvesWithoutRegression:boolean
}
export interface ScenarioReport<S extends RevisionState,K extends string,W extends WritableField<S>> {
  schema:'compose.scenarios/1'; pin:string; planPin:string; metric:K; order:Order
  cases:ScenarioEvidence<S,K,W>[]; rows:ScenarioRow<K>[]
}
/** Compare one trusted source snapshot over detached cases. No owner, adoption,
 * live write or automatic winner; case evidence is ordinary portable evidence. */
export function compareScenarios<
  S extends RevisionState=DocumentState,
  K extends string=string,
  W extends WritableField<S>=WritableField<S>
>(plan:string|InlinePlan<K,W>|DraftPlan<K,W,S[W]>,cases:readonly ScenarioCase<S>[],options?:{workers?:number;timeoutMs?:number}):Promise<ScenarioReport<S,K,W>>

export function executableDocumentStore<S extends RevisionState = DocumentState, R extends DocumentPair<S> = DocumentPair<S>>(executable:string,args?:readonly string[],options?:{timeoutMs?:number}):AsyncDocumentStorage<S,R>

export function fetchDocumentStore<S extends RevisionState = DocumentState,R extends DocumentPair<S> = DocumentPair<S>>(endpoint:string,options?:{headers?:Readonly<Record<string,string>>;timeoutMs?:number}):AsyncDocumentStorage<S,R>
/** Explicit persistent storage process; no reconnect/retry; caller closes it. */
export function residentDocumentStore<S extends RevisionState = DocumentState,R extends DocumentPair<S> = DocumentPair<S>>(executable:string,args?:readonly string[],options?:{timeoutMs?:number}):AsyncDocumentStorage<S,R>&{close():void}
/** Sequential bounded resident storage producer; caller owns streams and CAS. */
export function serveResidentStorage<S extends RevisionState = DocumentState,R extends DocumentPair<S> = DocumentPair<S>>(storage:AsyncDocumentStorage<S,R>,options?:{stdin?:AsyncIterable<Uint8Array>;stdout?:StorageByteOutput}):Promise<void>

/** Complete bounded storage request; a rejection never means definite CAS false.
 * The application owns authentication, identity and the state+journal transaction. */
export function handleStorageFrame<S extends RevisionState = DocumentState, R extends DocumentPair<S> = DocumentPair<S>>(frame:Uint8Array,storage:AsyncDocumentStorage<S,R>):Promise<Uint8Array>
/** Node Writable completion callback (boolean return is backpressure). */
export interface StorageByteOutput {
  write(chunk: Uint8Array, callback: (error?: Error | null) => void): boolean
}
/** Read one bounded request and EOF, then write its sole confirmed acknowledgement.
 * Streams and application callbacks are caller-owned; no deadline or retries. */
export function serveExecutableStorage<S extends RevisionState = DocumentState, R extends DocumentPair<S> = DocumentPair<S>>(options:AsyncDocumentStorage<S,R>&{stdin?:AsyncIterable<Uint8Array>;stdout?:StorageByteOutput}):Promise<void>
/** Byte cap including the trailing LF, for application-owned bounded HTTP reads. */
export const STORAGE_LIMIT: 8388608

export type SQLiteTableScalar = string | number | null
export interface SQLiteTableProjectionCollection {
  table:string
  view?:never
  /** Fully owned scoped STRICT WITHOUT ROWID rows, including explicit creation/deletion. */
  membership?:'owned'
  scopeColumn:string
  scopeValue:string|number
  keyColumn:string
  fields:readonly string[]
  writable:readonly string[]
}
export interface SQLiteViewProjectionCollection {
  view:string
  table?:never
  membership?:never
  scopeColumn:string
  scopeValue:string|number
  keyColumn:string
  fields:readonly string[]
  writable:readonly []
}
export type SQLiteProjectionCollection = SQLiteTableProjectionCollection | SQLiteViewProjectionCollection
export type SQLiteTableProjectionState<C extends Record<string,SQLiteProjectionCollection>> =
  RevisionState & { [N in keyof C]: Array<Record<C[N]['fields'][number],SQLiteTableScalar>> }
/** A logical draft nests existing disjoint collections; SQL mapping order is unchanged. */
export type SQLiteProjectionGroups<C extends Record<string,SQLiteProjectionCollection>> =
  Record<string,readonly (Extract<keyof C,string>)[]>
export type SQLiteGroupedProjectionState<C extends Record<string,SQLiteProjectionCollection>,G extends SQLiteProjectionGroups<C>> =
  RevisionState &
  Omit<SQLiteTableProjectionState<C>,G[keyof G][number]> &
  { [N in keyof G]: Pick<SQLiteTableProjectionState<C>,G[N][number]> }
export function sqliteTableProjectionStore<const C extends Record<string,SQLiteProjectionCollection>,const G extends SQLiteProjectionGroups<C>>(
  db:SQLiteDocumentConnection,options:{resource:string;revision:{table:string;keyColumn:string;key:string|number;column:string};collections:C;groups:G;partitionedTables?:readonly string[]}
):AsyncDocumentStorage<SQLiteGroupedProjectionState<C,G>,DocumentPair<SQLiteGroupedProjectionState<C,G>>&{resource:string;journal:string|null;readonly mappingFingerprint:string}>
export function sqliteTableProjectionStore<const C extends Record<string,SQLiteProjectionCollection>>(
  db:SQLiteDocumentConnection,options:{resource:string;revision:{table:string;keyColumn:string;key:string|number;column:string};collections:C;groups?:never;partitionedTables?:readonly string[]}
):AsyncDocumentStorage<SQLiteTableProjectionState<C>,DocumentPair<SQLiteTableProjectionState<C>>&{resource:string;journal:string|null;readonly mappingFingerprint:string}>

/** Group existing top-level fields into one logical editable field, retaining
 * the original flat application document and atomically storing its journal.
 * Mapping is pinned when the owner is enrolled. */
export interface DocumentGroupOptions<G extends string,F extends string> {group:G;fields:readonly F[]}
export type GroupedDocument<S extends RevisionState,G extends string,F extends Exclude<Extract<keyof S,string>,'revision'|'_janus'>> = RevisionState & Omit<S,F> & Record<G,Pick<S,F>>
export function groupedDocumentStore<S extends RevisionState,R extends DocumentPair<S>,G extends string,F extends Exclude<Extract<keyof S,string>,'revision'|'_janus'>>(storage:DocumentStorage<S,R>,options:DocumentGroupOptions<G,F>):DocumentStorage<GroupedDocument<S,G,F>>
export function asyncGroupedDocumentStore<S extends RevisionState,R extends DocumentPair<S>,G extends string,F extends Exclude<Extract<keyof S,string>,'revision'|'_janus'>>(storage:AsyncDocumentStorage<S,R>,options:DocumentGroupOptions<G,F>):AsyncDocumentStorage<GroupedDocument<S,G,F>>

/** Existing app-owned JSON TEXT column with an explicit typed composite key.
 * State and separate projection journal are committed within one transaction. */
export function sqliteJSONColumnStore<S extends RevisionState=DocumentState>(db:SQLiteDocumentConnection,options:{resource:string;table:string;keys:Readonly<Record<string,string|number>>;column:string}):AsyncDocumentStorage<S,DocumentPair<S>&{resource:string;journal:string|null;readonly mappingFingerprint:string;projectionIdentity:string}>

/** Two or more existing JSON object/array columns with an external integer revision.
 * The named logical group, revision and journal are one application-owned SQLite transaction. */
export interface SQLiteJSONDocumentColumn {table:string;keys:Readonly<Record<string,string|number>>;column:string}
export type JSONDocumentValue = JsonValue[] | { [key:string]:JsonValue }
export type SQLiteJSONDocumentProjectionState<G extends string,D extends Readonly<Record<string,SQLiteJSONDocumentColumn>>> = RevisionState & Record<G,{[K in keyof D]:JSONDocumentValue}>
export function sqliteJSONDocumentProjectionStore<G extends string,D extends Readonly<Record<string,SQLiteJSONDocumentColumn>>>(db:SQLiteDocumentConnection,options:{resource:string;revision:SQLiteJSONDocumentColumn;group:G;documents:D}):AsyncDocumentStorage<SQLiteJSONDocumentProjectionState<G,D>,DocumentPair<SQLiteJSONDocumentProjectionState<G,D>>&{resource:string;journal:string|null;readonly mappingFingerprint:string;projectionIdentity:string}>

/** Caller-owned immutable content-addressed archive. Confirm durable put,
 * retain exact content by pin, and return it unchanged on read. */
export interface ComposeReviewArchive {
  read(pin:string):unknown | PromiseLike<unknown>
  put(pin:string,chunk:JsonValue):boolean | PromiseLike<boolean>
}
export interface ReviewArchiveHead {schema:'janus.compose-review-archive/1';pin:string;count:number;last:string}
export interface ReviewArchiveCompaction {committed:boolean;archived:number;head:ReviewArchiveHead|null}
export class ArchiveCommitUncertain extends Error {readonly owner:string;readonly head:ReviewArchiveHead}
export function compactComposeReviews<S extends RevisionState,R extends DocumentPair<S>>(storage:AsyncDocumentStorage<S,R>,archive:ComposeReviewArchive,options:{owner:string;retainLatest?:number;maxArchive?:number;maxChunks?:number}):Promise<ReviewArchiveCompaction>
export function inspectArchivedReview<S extends RevisionState,R extends DocumentPair<S>,K extends string=string,W extends WritableField<S>=WritableField<S>>(storage:AsyncDocumentStorage<S,R>,archive:Pick<ComposeReviewArchive,'read'>,options:{owner:string;review:string;maxChunks?:number}):Promise<ComposeInspection<S,K,W>&{archived:true;archivePin:string}>
export function recoverArchivedReceipt<S extends RevisionState,R extends DocumentPair<S>,K extends string=string>(storage:AsyncDocumentStorage<S,R>,archive:Pick<ComposeReviewArchive,'read'>,options:{owner:string;review:string;action:'adopt'|'undo';key:string;maxChunks?:number}):Promise<Receipt<S,K>>

/** Explicit existing JSON files owned by one trusted dedicated local bare Git
 * ref. The revision file contains a JSON integer; journal is a separate path. */
export function gitTreeProjectionStore<S extends RevisionState=DocumentState>(repository:string,options:{ref:string;revision:string;files:Record<Exclude<Extract<keyof S,string>,'revision'|'_janus'>,string>;journal:string}):Promise<AsyncDocumentStorage<S,DocumentPair<S>&{commit:string;mapping:string}>&{readonly repo:string;readonly ref:string}>

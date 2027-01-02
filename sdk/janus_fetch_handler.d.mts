import type { AsyncDocumentStorage, DocumentPair, RevisionState, DocumentState } from './janus_compose.mjs'

/** Request metadata only; headers are an independent copy. The signal covers
 * authorization and request-body ingress, not an application transaction. */
export interface FetchStorageAuthorization {
  readonly url: string
  readonly method: 'POST'
  readonly headers: Headers
  readonly signal: AbortSignal
}
export interface FetchStorageOptions<S extends RevisionState = DocumentState,R extends DocumentPair<S> = DocumentPair<S>> {
  /** Select the exact authorized cooperating storage; null denies access. */
  authorize(context:FetchStorageAuthorization): AsyncDocumentStorage<S,R> | null |
    PromiseLike<AsyncDocumentStorage<S,R> | null>
  /** Authorization and input-body budget in ms, 1–60,000, default 5,000.
   * Does not cancel, time out, or retry the application's CAS. */
  inputTimeoutMs?:number
}
/** Framework-neutral Request/Response adapter, no listening server or
 * authority. Only confirmed storage replies receive HTTP 200. A failed or
 * missing response never implies a negative CAS. */
export function fetchStorageHandler<S extends RevisionState = DocumentState,R extends DocumentPair<S> = DocumentPair<S>>(
  request:Request,options:FetchStorageOptions<S,R>):Promise<Response>
export const STORAGE_LIMIT:8388608

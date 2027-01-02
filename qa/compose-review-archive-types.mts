import {
  compactComposeReviews, inspectArchivedReview, recoverArchivedReceipt, ArchiveCommitUncertain,
  type AsyncDocumentStorage, type DocumentPair, type ComposeReviewArchive,
  type ReviewArchiveCompaction, type ReviewArchiveHead, type Receipt
} from '../sdk/janus_compose.mjs'

interface State { revision: number; jobs: { id: string; done: boolean }[] }
interface Pair extends DocumentPair<State> { snapshot: string }
declare const storage: AsyncDocumentStorage<State, Pair>
declare const archive: ComposeReviewArchive
declare const owner: string
declare const review: string
const a: ComposeReviewArchive = {
  read: async pin => ({ pin }),
  put: async (pin, chunk) => Boolean(pin && chunk)
}
const result: ReviewArchiveCompaction = await compactComposeReviews(storage, archive, {owner, retainLatest: 2, maxArchive: 8, maxChunks: 64})
const head: ReviewArchiveHead|null = result.head
const detail = await inspectArchivedReview(storage, {read: archive.read}, {owner, review})
const archived: true = detail.archived
const receipt: Receipt<State> = await recoverArchivedReceipt(storage, archive, {owner, review, action: 'undo', key: 'undo-1'})
const jobs: State['jobs'] = receipt.state.jobs
try { await compactComposeReviews(storage, archive, {owner}) } catch (e) {
  if (e instanceof ArchiveCommitUncertain) {
    const expected: ReviewArchiveHead = e.head
    void expected
  }
}
// @ts-expect-error require mutable archive for compaction
await compactComposeReviews(storage, {read: archive.read}, {owner})
// @ts-expect-error owner required
await inspectArchivedReview(storage, archive, {review})
// @ts-expect-error action constrained
await recoverArchivedReceipt(storage, archive, {owner, review, action: 'delete', key: 'x'})
// @ts-expect-error key required
await recoverArchivedReceipt(storage, archive, {owner, review, action: 'adopt'})
// @ts-expect-error durable acknowledgement must be boolean
const bad: ComposeReviewArchive = {read: async () => null, put: async () => 'yes'}
// @ts-expect-error retention is numeric
await compactComposeReviews(storage, archive, {owner, retainLatest: '2'})
void [a, head, archived, jobs, bad]

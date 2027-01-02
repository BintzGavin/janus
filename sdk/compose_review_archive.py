"""Explicit immutable archive of a Compose owner's retired review prefix.
Archive callbacks must own durable content-addressed storage. Live journal
changes use the original application CAS; no callback retries.
"""
import copy
import re
if __package__:
    from .janus_codec import _check as check,_num as num,_raw as raw,_hash as hash_value
    from .janus_owner import result
    from .compose_document_client import _Application
else:
    from janus_codec import _check as check,_num as num,_raw as raw,_hash as hash_value
    from janus_owner import result
    from compose_document_client import _Application

_SCHEMA='janus.compose-review-archive/1'
_SPEC={'store':'json','clock':'revision','gate':'eligible','contract':'compose.json/1'}
def _pin(x):return type(x) is str and re.fullmatch('[0-9a-f]{64}',x) is not None
def _exact(x,keys):return type(x) is dict and set(x)==set(keys)
def _head(x):
    check(x is None or _exact(x,('schema','pin','count','last')) and x['schema']==_SCHEMA and _pin(x['pin']) and num(x['count']) and x['count']>0 and _pin(x['last']),'invalid review archive head')
    return x
def _metadata(pair,owner):
    check(type(owner) is str and bool(owner) and type(pair) is dict and type(pair.get('state')) is dict,'expected original Compose owner')
    meta=pair.get('meta')
    check(type(meta) is dict and meta.get('schema')=='janus.document/1' and meta.get('owner')==owner and raw(meta.get('spec'))==raw(_SPEC) and num(meta.get('serial')) and type(meta.get('reviews')) is list and num(pair['state'].get('revision')),'wrong document owner or application contract')
    head=_head(meta.get('reviewArchive'))
    return meta,head
def _binding(owner):return hash_value({'owner':owner,'spec':_SPEC})
def _details(r,owner):
    check(type(r) is dict and _pin(r.get('id')) and type(r.get('plan')) is dict and r['plan'].get('owner')==owner and hash_value(r['plan'])==r['id'],'unknown or damaged archived decision')
    detail=dict(**result(r),owner=owner,**(dict(requests=r['native']) if 'native'in r else {}),inputs=r['plan']['inputs'],before=r['before'],adopt=r.get('adopt'),undo=r.get('undo'))
    bundle,pin=_Application().prepare(detail)
    return {**detail,'pin':pin,'bundle':bundle}
def _add_links(rows,links,owner,review=None):
    found=None
    for r in rows:
        detail=_details(r,owner)
        check(detail['id'] not in links and 'prior'in r and (r['prior'] is None or _pin(r['prior'])),'duplicate or invalid review lineage')
        links[detail['id']]=r['prior']
        if detail['id']==review:found=detail
    return found
def _chunk(owner,previous,rows):
    return {'schema':_SCHEMA,'owner':owner,'binding':_binding(owner),'previous':previous,'reviews':rows}
def _new_head(chunk):
    prior=chunk['previous'];rows=chunk['reviews']
    count=(prior['count'] if prior else 0)+len(rows)
    check(num(count),'review archive count exceeded')
    return {'schema':_SCHEMA,'pin':hash_value(chunk),'count':count,'last':rows[-1]['id']}
def _verify_chunk(chunk,head,owner):
    check(_exact(chunk,('schema','owner','binding','previous','reviews')) and chunk['schema']==_SCHEMA and chunk['owner']==owner and chunk['binding']==_binding(owner),'invalid review archive chunk')
    prev=_head(chunk['previous']);rows=chunk['reviews']
    check(type(rows) is list and 1<=len(rows)<=64 and (not prev or prev['count']<head['count']),'invalid review archive length')
    check(all(type(r) is dict and _pin(r.get('id')) for r in rows) and len({r['id'] for r in rows})==len(rows),'invalid archived review IDs')
    check(_new_head(chunk)==head,'review archive chunk identity mismatch')
    return chunk
def _load(archive,head,owner):
    return _verify_chunk(archive.read(head['pin']),head,owner)
def _lineage(meta,head,archive,owner,max_chunks,review=None):
    # Removal batches may skip an adoption that remains undoable. Original
    # prior links are never rewritten; reconstruct the complete linear history
    # across immutable chunks and the active ordered subsequence.
    links={};active=[r.get('id') for r in meta['reviews']]
    _add_links(meta['reviews'],links,owner)
    active_set=set(active);found=None;found_pin=None
    count=0
    while head:
        check(count<max_chunks,'review archive traversal bound reached')
        chunk=_load(archive,head,owner)
        detail=_add_links(chunk['reviews'],links,owner,review)
        if detail:found=detail;found_pin=head['pin']
        head=chunk['previous'];count+=1
    if links:
        check(bool(active),'archived owner lost its active suffix')
        current=active[-1];seen=set();active_back=[]
        while current is not None:
            check(current in links and current not in seen,'review archive prior chain changed')
            seen.add(current)
            if current in active_set:active_back.append(current)
            current=links[current]
        check(len(seen)==len(links) and active_back==list(reversed(active)),'review archive lineage disconnected')
    return found,found_pin,count
def _callbacks(storage,archive,write=False):
    check(callable(getattr(storage,'read',None)) and callable(getattr(archive,'read',None)) and (not write or callable(getattr(storage,'commit',None)) and callable(getattr(archive,'put',None))),'expected trusted storage and archive callbacks')

class ArchiveCommitUncertain(RuntimeError):
    def __init__(self,owner,head):
        super().__init__('review archive publication uncertain; reopen original owner and inspect archive head')
        self.owner=owner;self.head=copy.deepcopy(head)

def compact_compose_reviews(storage,archive,*,owner,retain_latest=2,max_archive=64,max_chunks=256):
    """Archive retired reviews, retaining current undo and newest reviews.

    Original prior links remain intact even across protected active gaps.

    Archive.put(pin,chunk) must durably accept immutable content, return True
    and permit exact readback. A stale live CAS leaves unreferenced chunks;
    it never removes unarchived evidence. This is not cross-store atomicity.
    """
    _callbacks(storage,archive,True)
    check(type(retain_latest)is int and 1<=retain_latest<=32 and type(max_archive)is int and 1<=max_archive<=64 and type(max_chunks)is int and 1<=max_chunks<=4096,'invalid review archive bounds')
    prior=storage.read();meta,head=_metadata(prior,owner);rows=meta['reviews']
    _,_,old_chunks=_lineage(meta,head,archive,owner,max_chunks)
    # Even with later prepared reviews, a still-current adoption can be
    # reversed. Retain it, but retire other old reviews around the gap.
    retired=[]
    for r in rows[:max(0,len(rows)-retain_latest)]:
        if len(retired)>=max_archive:break
        adopt=r.get('adopt')
        if adopt and not r.get('undo') and adopt['state']['revision']>=prior['state']['revision']:continue
        retired.append(r)
    cut=len(retired)
    if not cut:return {'committed':True,'archived':0,'head':head}
    ids={r['id'] for r in retired}
    check(num(meta['serial']+1),'cannot write review archive')
    chunks=[];at=0;next_head=head
    while at<cut:
        accepted=None
        for end in range(at+1,cut+1):
            candidate=_chunk(owner,next_head,retired[at:end])
            try:new_head=_new_head(candidate)
            except ValueError as e:
                if str(e)!='handoff too large':raise
                break
            accepted=(candidate,new_head,end)
        check(accepted is not None,'single review exceeds archive chunk bound')
        chunk,new_head,at=accepted
        chunks.append((chunk,new_head));next_head=new_head
    check(old_chunks+len(chunks)<=max_chunks,'review archive traversal bound reached')
    # Stage every immutable chunk and verify it before shrinking live history.
    # Archive persistence/durability is application-owned.
    for chunk,new_head in chunks:
        check(archive.put(new_head['pin'],copy.deepcopy(chunk)) is True,'archive storage did not confirm immutable chunk')
        check(raw(_load(archive,new_head,owner))==raw(chunk),'archive readback changed')
    replacement={'state':prior['state'],'meta':{**meta,'serial':meta['serial']+1,'reviews':[r for r in rows if r['id'] not in ids],'reviewArchive':next_head}}
    try:committed=storage.commit(prior,replacement)
    except BaseException as cause:raise ArchiveCommitUncertain(owner,next_head) from cause
    if type(committed) is not bool:raise ArchiveCommitUncertain(owner,next_head)
    return {'committed':committed,'archived':cut if committed else 0,'head':next_head if committed else head}

def inspect_archived_review(storage,archive,*,owner,review,max_chunks=256):
    """Read only an archived decision proven reachable from the current head."""
    _callbacks(storage,archive)
    check(_pin(review) and type(max_chunks)is int and 1<=max_chunks<=4096,'invalid archived review lookup')
    pair=storage.read();meta,head=_metadata(pair,owner)
    check(not any(r.get('id')==review for r in meta['reviews']),'review is still active; use the original session')
    found,pin,_=_lineage(meta,head,archive,owner,max_chunks,review)
    check(found is not None,'unknown archived decision')
    return {**found,'archived':True,'archivePin':pin}
def recover_archived_receipt(storage,archive,*,owner,review,action,key,max_chunks=256):
    h=inspect_archived_review(storage,archive,owner=owner,review=review,max_chunks=max_chunks)
    check(action in ('adopt','undo')and type(key)is str and bool(key)and h.get('requests',{}).get(action)==key and h.get(action),'no matching confirmed archived receipt')
    if action=='undo':check(h['undo']['parent']==h['adopt']['id'],'wrong parent receipt')
    return h[action]

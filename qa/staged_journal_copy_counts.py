"""Count top-level detached review-forest copies separately from timing."""
from staged_journal_benchmark import setup,async_compose_document_client
import asyncio,copy
import janus_async_document as stage

async def copies():
 for name,count in [('library',120),('work-orders',220)]:
  db,storage,propose,score,expected=setup(name,count,'async')
  c=await async_compose_document_client(storage,create=True)
  try:
   for _ in range(5):r=await c.compare_drafts('rows',propose,score,metric='score',policy_id=name+'/fixed-v1')
   real=copy.deepcopy; depth=0; events=[]
   def tracked(x,*a,**kw):
    nonlocal depth
    if depth==0:
     rows=None
     if type(x)is dict and type(x.get('meta'))is dict and type(x['meta'].get('reviews'))is list:rows=x['meta']['reviews']
     elif type(x)is list and x and all(type(y)is dict and 'plan'in y and 'id'in y for y in x):rows=x
     if rows is not None:events.append(len(rows))
    depth+=1
    try:return real(x,*a,**kw)
    finally:depth-=1
   for label,fn in [('state',lambda:c.state()),('inspect',lambda:c.inspect(r['id'])),('compare',lambda:c.compare_drafts('rows',propose,score,metric='score',policy_id=name+'/fixed-v1'))]:
    events.clear();copy.deepcopy=tracked;stage.deepcopy=tracked
    try:await fn()
    finally:copy.deepcopy=real;stage.deepcopy=real
    print(name,label,'forest copies',len(events),'rows copied',sum(events),events)
  finally:c.close();db.close()
asyncio.run(copies())

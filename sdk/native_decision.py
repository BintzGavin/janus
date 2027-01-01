"""Opt-in native proposal client bridge, scoped to ONE Python-owned SQLite review."""
import contextlib,json,sys
from pathlib import Path
if __package__:
    from .janus_owner import Owner,check,raw,read
else:
    from janus_owner import Owner,check,raw,read

def handle(project,owner,id,state,mode,body):
    root=Path(project)
    check(mode=='oneshot' and Path(state)==root/'app.db'and read(root/'identity.json').get('runtime')=='python','requires dedicated Python SQLite project')
    req=json.loads(body)
    action,q=req['action'],req['params']
    with contextlib.closing(Owner(root))as c:
        check(c.owner==owner,'wrong owner')
        def inspect():
            h=c.request('inspect',id,native={})
            check(h['status']!='archived','read-only legacy review')
            return h
        h=inspect()
        def plan(i):
            check(type(i)is int and 0<=i<len(h['inputs']),'bad index')
            quote=h['quotes'][i]
            check(quote[c.gate]is True,'excluded')
            return dict(decision=id,store=owner,base=h['revision'],index=i,input=h['inputs'][i],
                        quote=quote,score=quote[h['metric']]*(1 if h['order']=='min'else -1))
        if action=='preview':return plan(q['index'])
        key=q['key']
        check(type(key)is str and 1<=len(key)<=128,'invalid key')
        if action=='adopt':
            p=json.loads(q['plan'])
            check(raw(p)==raw(plan(p['index'])),'wrong preview')
            c.request('approve',id,p['index'],native=q)
        elif action=='undo':
            check(q['store']==owner,'wrong destination')
            c.request('undo',id,native=q)
        else:check(action=='receipt','unsupported action')
        h=inspect()
        name=next((k for k,v in h['keys'].items()if v==key),None)
        check(name and h[name]and action in (name,'receipt'),'receipt unavailable')
        event=h[name]
        return dict(action=name,store=owner,key=key,revision=event['state'][c.clock],linkId=event['id'],
                    plan=plan(h['index']),parent=h['keys']['adopt']if name=='undo'else '')

def configure(project,id,file):
    """Pin the installed release and one selected review. Approval is always separate."""
    path=Path(__file__).resolve()
    root=Path(project).resolve()
    check(read(root/'identity.json').get('runtime')=='python','requires a Python SQLite project')
    with contextlib.closing(Owner(root))as c:
        h=c.request('inspect',id)
        check(h['status']=='prepared' and c.request('history')[-1]['id']==id,'choose the latest prepared review')
        check(raw(c.view())==raw(h['before']),'resume and inspect the changed project')
        plans=[dict(label='i'+str(i),params=dict(index=i))for i,q in enumerate(h['quotes'])if q[c.gate]]
        check(plans,'no eligible choices')
        sources=[path,path.with_name('janus_owner.py'),path.with_name('janus_codec.py'),root/'identity.json',root/'app.py']
        descriptor=dict(name='janus4',fields=['index'],argv=[sys.executable,'-BS',str(path),str(root),c.owner,id],
                        sources=list(map(str,sources)),checkpoint_argv=[])
    with open(file,'x')as out:json.dump(descriptor,out)
    return plans

if __name__=='__main__':
    try:
        if sys.argv[1]=='configure':result=configure(*sys.argv[2:])
        else:result=dict(status=200,result=handle(*sys.argv[1:]))
        print(json.dumps(result,separators=(',',':')))
    except Exception as e:raise SystemExit(str(e))

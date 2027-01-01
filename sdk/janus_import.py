"""Import a closed Recheck 1 SQLite snapshot without adopting a coordinator intent."""
import json,re,os,sqlite3,subprocess,tempfile,uuid
from contextlib import closing
from pathlib import Path
if __package__:
    from .janus_owner import read,sha,check,digest,raw,callbacks
else:
    from janus_owner import read,sha,check,digest,raw,callbacks

def compact(v,sort=False):
    return json.dumps(v,sort_keys=sort,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def name(key):
    check(isinstance(key,str)and re.fullmatch('[0-9a-f]{64}',key),'invalid archive key')
    return key
def sealed(folder,key):
    p=folder/name(key)
    check(p.is_file()and not p.is_symlink(),'missing archived object')
    data=p.read_bytes()
    check(sha(data)==key,'archive digest mismatch')
    return json.loads(data)
def jh(path):
    data=path.read_bytes()
    obj=json.loads(data[69:-1])
    check(data==b'JH1\n'+digest(obj).encode()+b'\n'+raw(obj)+b'\n','bad handoff record')
    return obj

def port(folder,owners,application):
    """Read the Port JSON ledger and its matching head, with no repair or invocation."""
    work=read(folder/'work')
    book=work.pop('_port_v1')
    owner=book['id']
    check(owners.get(owner)==application and read(folder/'identity')['owner']==owner,'different trial owner')
    check(read(folder/'work.head')==dict(id=owner,n=len(book['rows']),hash=sha(compact(book))),'incomplete trial head')
    check(sha(compact(work))==book['physical'],'changed trial')
    state={k:work[k]for k in ('revision','model','active','head','data','pending')}
    check(sha(compact(state))==book['view'],'changed view')
    return book,state

def linked(folder,key,card,link,owners,commits,seen,expected):
    check(link['trial']==('r'+key if card['previous']else'trial'),'wrong trial')
    home=folder/link['trial']/'owner'
    book,view=port(home,owners,card['application'])
    oid=book['id']
    planid=name(link['decision'])
    i=link['index']
    check(type(i)is int and 0<=i<len(card['options'])and card['options'][i]['ok'],'invalid selection')
    root=home/'plans'
    plan=jh(root/(planid+'.plan'))
    check(digest(plan)==planid and plan['v']==1 and plan['kind']=='decision'and plan['owner']==oid and
          plan['base']==card['revision']and len(plan['quotes'])==len(plan['inputs'])==len(card['options']),'wrong plan')
    for choice,inp,q in zip(card['options'],plan['inputs'],plan['quotes'],strict=True):
        expected_words={f'word{j}':int(choice['bundle'][j*8:8*j+8],16)for j in range(8)}
        check(inp==expected_words and all(q.get(k)==v for k,v in choice.items()),'review differs from decision')
    rows=book['rows']
    check(len(rows)in (1,2),'unresolved coordinator intent')
    parts=['plan','apply']+(['undo']if len(rows)==2 else [])
    check({p.name for p in root.iterdir()}=={planid+'.'+p for p in parts},'unexpected or unresolved trial markers')
    check(jh(root/(planid+'.apply'))==dict(id=planid,index=i),'wrong authorization')
    before=expected['before']
    evidence=[]
    for j,event in enumerate(rows):
        expected_state=expected['after']if not j else {**before,'revision':card['revision']+2}
        if j:check(jh(root/(planid+'.undo'))==dict(id=planid,parent=rows[0]['id']),'wrong reversal')
        check(event['key']==('hu'if j else'ha')+planid[:30]and event['base']==card['revision']+j and
              event['parent']==(rows[0]['id']if j else None)and event['state']==expected_state and
              event['input']==(None if j else plan['inputs'][i])and event['quote']==(None if j else plan['quotes'][i]),
              'wrong coordinator receipt')
        eventid=event['id']
        check(eventid not in seen and eventid in commits,'missing or duplicate application receipt')
        decision,receipt=commits[eventid]
        seen.add(eventid)
        check(decision==planid and receipt==dict(commit=receipt['commit'],application=card['application'],
              owner=oid,decision=planid,index=i,event=eventid,action='restore'if j else'apply',
              parent=evidence[0]['commit']if j else None,revision=expected_state['revision'],
              active=expected_state['active'],bundle=card['options'][i]['bundle'],state=sha(compact(expected_state,True))),
              'application receipt mismatch')
        evidence.append(receipt)
    check(view==rows[-1]['state'],'latest state differs from receipt')
    return dict(link=link,plan=plan,ownerReceipts=rows,applicationReceipts=evidence),view

def capture(folder,db):
    reviews=folder/'reviews'
    latest=name((reviews/'latest').read_text())
    seen=set()
    todo=[]
    key=latest
    while key is not None:
        check(key not in seen,'cycle')
        seen.add(key)
        h=sealed(reviews,key)
        todo.append((key,h))
        key=h['previous']
    app=todo[0][1]['application']
    binding=dict(db.execute('SELECT owner,application FROM janus_binding'))
    check(set(binding.values())=={app},'ambiguous application')
    commits={e:(d,json.loads(r))for e,d,r in db.execute('SELECT event,decision,receipt FROM janus_commits')}
    root=folder/'trial'
    trial,_=port(root/'owner',binding,app)
    trials={trial['id']}
    assets=root/'objects'
    used=set()
    names={'latest'}
    data=[]
    snapshot=None
    linked_owners=set()
    for key,h in reversed(todo):
        names.add(key)
        before=sealed(assets,h['base'])
        check(h['application']==app and h['revision']==before['revision'],'history owner or revision mismatch')
        if snapshot:check(h['revision']>snapshot['revision'],'non-increasing history')
        model=sealed(assets,before['model'])
        batch=sealed(assets,h['batch'])
        check(h['options']and h['options'][0]['source']==before['active'],'missing incumbent')
        inputs=[];bundles=[];outputs=[]
        for title,option in zip(h['names'],h['options'],strict=True):
            m=sealed(assets,option['bundle'])
            check(m['version']==1 and m['model']==before['model']and m['source']==option['source']and
                  m['base']==h['base']and m['batch']==h['batch'],'bundle lineage mismatch')
            policy=sealed(assets,m['source'])
            result=sealed(assets,m['result'])
            expected=dict(score=result['score'],steps=result['steps'],effects=len(result['effects']),
                          ok=result.get('eligible',True),reason=result.get('reason',''))
            check(all(option[k]==v for k,v in expected.items())and
                  ('metrics'not in option or option['metrics']==result.get('metrics',{})),'altered comparison')
            bundles.append(m);outputs.append(result)
            inputs.append(dict(name=title,source=policy,events=batch))
        win=max((j for j,o in enumerate(h['options'])if o['ok']),key=lambda j:h['options'][j]['score'],default=None)
        check(win==h['winner'],'incorrect historic recommendation')
        link=reviews/(key+'.link')
        proof=None;selected=None;receipt=None;snapshot=before
        state='superseded'if key!=latest else'unsubmitted'
        if link.exists():
            names.add(link.name)
            request=read(link)
            selected=request['index']
            check(type(selected)is int and 0<=selected<len(outputs),'bad choice')
            q=h['options'][selected];out=outputs[selected]
            after=dict(revision=h['revision']+1,model=before['model'],active=q['source'],head=q['bundle'],
                       data=out['data'],pending=before['pending']+out['effects'])
            proof,snapshot=linked(folder,key,h,request,binding,commits,used,dict(before=before,after=after))
            linked_owners.add(proof['plan']['owner'])
            trials.update(linked_owners)
            receipt=proof['applicationReceipts'][-1]['commit']
            state='restored'if len(proof['applicationReceipts'])==2 else'committed'
        summary=dict(id=key,prior=h['previous'],revision=h['revision'],status='archived',index=selected,
          receipt=receipt,superseded=state=='superseded',displayStatus=state,winner=win,metric='score',
          order='max',value=h['options'][win]['score']if win is not None else None)
        details=dict(**summary,before=before,owner=app,inputs=inputs,quotes=h['options'],archive=dict(
            format='recheck/1',review=h,model=model,bundles=bundles,outputs=outputs,proof=proof))
        data.append(dict(card=summary,details=details))
    check(set(p.name for p in reviews.iterdir())==names,'detached or missing history')
    check(trials==set(binding)and used==set(commits),'unpaired trials or commits')
    if trial['id']not in linked_owners:
        check(not trial['rows']and not list((root/'owner'/'plans').iterdir()),'unlinked intent')
    return app,snapshot,data


def import_recheck(source,destination,spec_file):
    """Offline copy. Original DB, objects, coordinator and receipts are never opened for writing."""
    root=Path(source).resolve(strict=True)
    dest=Path(destination).resolve()
    check(not dest.exists()and root not in dest.parents,'choose a new destination outside the original')
    spec_file=Path(spec_file).resolve()
    spec=read(spec_file)
    check(spec['store']=='sqlite'and spec['clock']=='revision'and spec['gate']=='ok','expected Recheck SQLite adapter')
    module=spec_file.parent/spec['app']
    check(module.suffix in ('.mjs','.py'),'expected standalone adapter')
    original=root/'business.db'
    check(original.is_file()and all(not Path(str(original)+s).exists()for s in ('-wal','-journal','-shm')),
          'close and checkpoint the original database first')
    with tempfile.TemporaryDirectory(dir=dest.parent)as tmp:
        target=Path(tmp)/'project'
        target.mkdir(mode=0o700)
        seed=target/'app.db'
        code=module.read_bytes()
        (target/('app'+module.suffix)).write_bytes(code)
        with closing(sqlite3.connect(original.as_uri()+'?mode=ro&immutable=1',uri=True))as db,closing(sqlite3.connect(seed))as out:
            check(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'damaged original')
            application,state,rows=capture(root,db)
            db.backup(out)
            origin=dict(format='recheck/1',application=application,count=len(rows),latest=rows[-1]['card']['id'],
                        anchor=digest([digest(r)for r in rows]))
            identity=dict(v=2,owner=str(uuid.uuid4()),spec=spec,source=sha(code),origin=origin)
            if module.suffix=='.py':identity['runtime']='python'
            with out:
                out.execute('BEGIN IMMEDIATE')
                out.execute('ALTER TABLE janus_binding RENAME TO recheck_binding')
                out.execute('CREATE TABLE janus_binding(binding TEXT PRIMARY KEY)')
                out.execute('INSERT INTO janus_binding VALUES(?)',(digest(identity),))
                out.execute('CREATE TABLE janus_reviews(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
                out.execute('CREATE TABLE janus_archive(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
                out.executemany('INSERT INTO janus_archive VALUES(?,?)',[(r['card']['id'],raw(r).decode())for r in rows])
        if module.suffix=='.py':
            with closing(sqlite3.connect(seed.as_uri()+'?mode=ro',uri=True))as db:
                view=callbacks(code).view(db)
        else:
            view=json.loads(subprocess.check_output(['node','--disable-warning=ExperimentalWarning',
                str(Path(__file__).with_name('owner_view.mjs')),str(target)],timeout=15))
        check(raw(view)==raw(dict(application=application,**state)),'unreviewed application change or incompatible adapter')
        (target/'identity.json').write_bytes(raw(identity))
        check(not dest.exists(),'destination already exists')
        target.rename(dest)
    return dict(owner=identity['owner'],revision=state['revision'],origin=origin)


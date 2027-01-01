"""One isolated copy per candidate, built from the same typed relational snapshot."""
import sqlite3,hashlib,json,re,contextlib,itertools,sys,os
from pathlib import Path
from types import SimpleNamespace as Namespace
def require(ok,msg):
    if not ok:raise ValueError(msg)
def encode(x):return json.dumps(x,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':'))
def digest(x):return hashlib.sha256(encode(x).encode()).hexdigest()
def module(text):
    # Trusted local source only. This is not a sandbox.
    scope={}
    exec(compile(text,'<frozen module>','exec'),scope)
    return Namespace(**scope)
def snapshot(db,tables):
    data={}
    for table in tables:
        require(re.fullmatch('[a-z][a-z0-9_]*',table) and not table.startswith(('sqlite_','janus_','trial_')),'invalid table')
        meta=db.execute('SELECT sql FROM sqlite_schema WHERE type="table" AND name=?',(table,)).fetchone()
        require(meta and not re.search('AUTOINCREMENT|REFERENCES|GENERATED|VIRTUAL',meta[0],re.I),'use plain tables')
        require(not db.execute('SELECT 1 FROM sqlite_schema WHERE tbl_name=? AND type IN ("trigger","index") AND sql IS NOT NULL',(table,)).fetchone(),'use self-contained table definitions')
        cols=db.execute(f'SELECT * FROM "{table}" LIMIT 0')
        names=[c[0]for c in cols.description]
        require(all(re.fullmatch('[a-z][a-z0-9_]*',n) for n in names),'unsupported column name')
        rows=[list(row)for row in db.execute(f'SELECT * FROM "{table}" ORDER BY 1')]
        require(all(type(r[0])is int and all(v is None or type(v) in (int,str) for v in r) for r in rows),'expected integer keys and integer, text or null data')
        require(len({r[0]for r in rows})==len(rows),'duplicate key')
        data[table]=dict(sql=meta[0],columns=names,rows=rows)
    return data
def insert(db,table,rows):
    if rows:db.executemany(f'INSERT INTO "{table}" VALUES('+','.join('?'*len(rows[0]))+')',rows)
def changes(before,after,writable):
    diff=[]
    for t in sorted(before):
        require(before[t]['sql']==after[t]['sql'],'schema changes excluded')
        a,b=({r[0]:r for r in s[t]['rows']}for s in (before,after))
        for k in sorted(a.keys()|b.keys()):
            if a.get(k)!=b.get(k):
                require(t in writable,'changed read-only input')
                diff.append([t,k,a.get(k),b.get(k)])
    return diff
def explicit_routes(routes,names):
    require(type(routes)is list and 1<=len(routes)<=64,'expected 1–64 explicit routes')
    seen=set()
    for path in routes:
        require(type(path)is list and 1<=len(path)<=12 and all(type(k)is str and k in names for k in path),'expected route of 1–12 known policy names')
        key=tuple(path)
        require(key not in seen,'duplicate route')
        seen.add(key)
    return routes
def extend_frozen(bundle,id,index,suffixes):
    require(type(index)is int and 0<index<len(bundle['variants']),'choose a saved non-current branch')
    prefix=bundle['variants'][index]['path']
    require(prefix and all(k in bundle['policies']for k in prefix),'invalid saved route')
    frozen={k:bundle[k]for k in ('app','policies','names','base','revision','pairs','python')}
    if type(suffixes)is dict:
        request=suffixes
        require(set(request)=={'routes','policies'} and type(request['policies'])is dict,'expected routes and policies')
        fresh=request['policies']
        require(1<=len(fresh)<=6 and len(frozen['names'])+len(fresh)<=24 and all(re.fullmatch('[a-z][a-z0-9_]*',k) and k!='current' and k not in frozen['policies'] and type(p)is str and p for k,p in fresh.items()),'expected 1–6 new policy names, at most 24 total')
        suffixes=request['routes']
        frozen['names']=[*frozen['names'],*fresh]
        explicit_routes(suffixes,frozen['names'])
        require(all(any(k in path for path in suffixes)for k in fresh),'every new policy must occur in a suffix')
        frozen['policies']={**frozen['policies'],**{k:Path(p).read_text()for k,p in fresh.items()}}
    require(type(suffixes)is list and len(suffixes)<=63,'expected 1–63 suffix routes')
    extra=explicit_routes(suffixes,frozen['names'])
    routes=explicit_routes([prefix,*[prefix+path for path in extra]],frozen['names'])
    return dict(frozen,routes=routes,extension=dict(review=id,pin=digest(bundle),index=index))
def freeze(db,app_path,files,*,pairs=True,routes=None):
    source=Path(app_path).read_text()
    app=module(source)
    policies={Path(p).stem:Path(p).read_text()for p in files}
    require(1<=len(policies)<=6 and len(policies)==len(files) and all(re.fullmatch('[a-z][a-z0-9_]*',k)for k in policies),'use one to six distinct named sources')
    require(not db.in_transaction,'need an idle owner')
    with db:
        db.execute('BEGIN')
        start=snapshot(db,app.tables)
        revision=epoch(db)
    frozen=dict(app=source,policies=policies,names=list(policies),base=start,revision=revision,pairs=pairs,python=sys.version.split()[0])
    if routes is not None:frozen['routes']=explicit_routes(routes,list(policies))
    return frozen
def worker_count(count):
    require(type(count)is int and 1<=count<=8,'workers must be an integer from 1 to 8')
    return count

def evaluate_route(frozen,image,maximum,path):
    app=module(frozen['app'])
    with contextlib.closing(sqlite3.connect(':memory:'))as branch:
        branch.deserialize(image)
        for k in path:module(frozen['policies'][k]).run(branch,app)
        branch.execute('PRAGMA query_only=ON')
        after=snapshot(branch,app.tables)
        patch=changes(frozen['base'],after,app.write)
        scores=app.score(branch)
        require(type(scores.get('ok'))is bool and type(scores.get(app.metric))is int,'invalid score')
        require(all(type(scores.get(k))is int for k in maximum),'missing constrained metric')
        scores['ok']=scores['ok'] and all(scores[k]<=n for k,n in maximum.items())
        return dict(path=list(path),scores=scores,patch=patch,after=digest(after)),app.metric,app.order

# Only immutable source and database bytes are sent to clean child processes.
# A live application-owning connection is never inherited or serialized.
_worker_data=None
def _init_route_worker(frozen,image,maximum):
    global _worker_data
    _worker_data=(frozen,image,maximum)

def _run_route_worker(path):
    return os.getpid(),evaluate_route(*_worker_data,path)

def evaluate(frozen,prior=None,reused=None,*,workers=1,execution=None):
    worker_count(workers)
    require(frozen['python']==sys.version.split()[0],'use the original Python version for replay')
    start=frozen['base'];policies=frozen['policies']
    if 'routes' in frozen:
        variants=[()]+[tuple(path) for path in explicit_routes(frozen['routes'],frozen['names'])]
    else:
        variants=[()]+[(k,) for k in frozen['names']]
        if frozen['pairs']:variants.extend(itertools.permutations(frozen['names'],2))
    app=module(frozen['app'])
    maximum=getattr(app,'maximum',{})
    require(type(maximum)is dict and all(type(k)is str and type(n)is int and k!='ok' for k,n in maximum.items()),'expected integer maximums')
    result=[]
    cache={}
    if prior and all(frozen[k]==prior[k] for k in ('app','revision','base','python')):
        for old in prior['variants']:
            if all(policies.get(k)==prior['policies'][k] for k in old['path']):
                cache[tuple(old['path'])]=old
    with contextlib.closing(sqlite3.connect(':memory:'))as seed:
        for t,desc in start.items():
            seed.execute(desc['sql'])
            insert(seed,t,desc['rows'])
        seed.commit()
        image=seed.serialize()
    missing=[path for path in variants if path not in cache]
    actual=min(workers,len(missing)) if missing else 0
    if execution is not None:
        execution.update(workersRequested=workers,workersUsed=1 if actual else 0,routesExecuted=len(missing),routesReused=len(variants)-len(missing))
    if actual>1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        # spawn, not fork: the application's SQLite connection remains
        # exclusively in the parent, even on Linux.
        with ProcessPoolExecutor(max_workers=actual,mp_context=multiprocessing.get_context('spawn'),
                                 initializer=_init_route_worker,initargs=(frozen,image,maximum))as pool:
            results=list(pool.map(_run_route_worker,missing))
            computed=dict(zip(missing,(value for _,value in results)))
            if execution is not None:execution['workersUsed']=len({pid for pid,_ in results})
    else:
        computed=None
    metric,order=app.metric,app.order
    for path in variants:
        if path in cache:
            result.append(cache[path])
            if reused is not None:reused.append('+'.join(path)or 'current')
        else:
            variant,metric,order=computed[path] if computed is not None else evaluate_route(frozen,image,maximum,path)
            result.append(variant)
    return dict(**frozen,variants=result,metric=metric,order=order,**(dict(maximum=maximum)if maximum else {}))

def epoch(db):return db.execute('SELECT revision FROM epoch WHERE id=1').fetchone()[0]
def info(db,tables):return dict(revision=epoch(db),state=digest(snapshot(db,tables)))
def project(bundle):return dict(revision=bundle['revision'],state=digest(bundle['base']))
def quote(v):
    return dict(**v['scores'],ok_for_adoption=bool(v['scores']['ok'] and v['patch']),
                strategy='+'.join(v['path'])or 'current',effect=digest(v['patch']),changed=len(v['patch']),outcome=v['after'])
def write(db,bundle,index,reverse=False):
    v=bundle['variants'][index]
    require(quote(v)['ok_for_adoption'],'unchanged or ineligible')
    before,after=digest(bundle['base']),v['after']
    if reverse:before,after=after,before
    expect=dict(revision=bundle['revision']+int(reverse),state=before)
    require(info(db,bundle['base'])==expect,'stale patch')
    for t,key,left,right in v['patch']:
        x,y=(right,left) if reverse else (left,right)
        if x is None:insert(db,t,[y])
        elif y is None:db.execute(f'DELETE FROM "{t}" WHERE "{bundle["base"][t]["columns"][0]}"=?',(key,))
        else:
            cols=bundle['base'][t]['columns']
            assignments=','.join(f'"{n}"=?' for n in cols[1:])
            db.execute(f'UPDATE "{t}" SET {assignments} WHERE "{cols[0]}"=?',(*y[1:],key))
    require(db.execute('UPDATE epoch SET revision=revision+1 WHERE id=1 AND revision=?',(expect['revision'],)).rowcount==1,'stale revision')
    state=info(db,bundle['base'])
    require(state['state']==after,'applied data differs from observed result')
    return state
def schema(db):
    db.execute('CREATE TABLE trial_evidence(pin TEXT PRIMARY KEY, body TEXT NOT NULL)')
def archive(db,bundle):
    body=encode(bundle)
    require(len(body)<=8*1024*1024,'experiment exceeds 8 MiB')
    pin=digest(bundle)
    with db:db.execute('INSERT OR IGNORE INTO trial_evidence VALUES(?,?)',(pin,body))
    return pin
def load(db,pin):
    row=db.execute('SELECT body FROM trial_evidence WHERE pin=?',(pin,)).fetchone()
    require(row,'missing evidence')
    b=json.loads(row[0])
    require(digest(b)==pin,'changed evidence')
    return b
def replay(db,pin):
    b=load(db,pin)
    frozen={k:b[k]for k in ['app','policies','names','base','revision','pairs','python']}
    if 'routes' in b:frozen['routes']=b['routes']
    if 'extension' in b:frozen['extension']=b['extension']
    require(digest(evaluate(frozen))==pin,'replay mismatch')
    return b

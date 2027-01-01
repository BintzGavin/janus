"""Trusted relational workload cases, without opening an application owner."""
import copy,re,sqlite3
if __package__:
    from .compose_model import freeze,snapshot,epoch,evaluate,quote,encode,digest,module,require
    from .janus_codec import _raw,_num
else:
    from compose_model import freeze,snapshot,epoch,evaluate,quote,encode,digest,module,require
    from janus_codec import _raw,_num

MAX_CASES=16
MAX_STATES=8*1024*1024
MAX_CASE_EVIDENCE=8*1024*1024
MAX_REPORT=32*1024*1024
_FIELDS=('app','policies','names','pairs','python')
_CASE_ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z')

def _common(frozen):
    require(type(frozen)is dict and all(k in frozen for k in _FIELDS) and 'extension' not in frozen,
            'expected ordinary SQLite Compose source plan')
    return {**{k:frozen[k] for k in _FIELDS},**({'routes':frozen['routes']} if 'routes' in frozen else {})}

def scenario_plan_pin(evidence):
    """Identity of the ordinary frozen source/route contract, not approval or
    proof of evidence authenticity. Compare a fresh live review before use."""
    return digest(_common(evidence))

def _check_connection(db):
    require(isinstance(db,sqlite3.Connection) and not db.in_transaction
            and db.isolation_level is not None
            and getattr(db,'autocommit',-1)==getattr(sqlite3,'LEGACY_TRANSACTION_CONTROL',-1),
            'scenario requires an idle SQLite connection with default transaction control')
    require(db.execute('PRAGMA query_only').fetchone()[0]==1,'scenario connection must be query_only')

def _cases(cases):
    require(type(cases) in (list,tuple) and 1<=len(cases)<=MAX_CASES,'expected 1–16 SQLite scenario cases')
    result=[];seen=set()
    for c in cases:
        require(type(c) in (list,tuple) and len(c)==2 and type(c[0])is str and _CASE_ID.fullmatch(c[0]) and c[0] not in seen,
                'expected unique scenario ID and SQLite connection')
        name,db=c;_check_connection(db);seen.add(name);result.append((name,db))
    return result

def _schema(base):
    return {name:(desc['sql'],desc['columns']) for name,desc in base.items()}

def _capture(db,tables):
    _check_connection(db)
    with db:
        db.execute('BEGIN')
        base=snapshot(db,tables)
        revision=epoch(db)
    return base,revision

def _relation(value,baseline,order):
    return 'equal' if value==baseline else 'better' if ((value<baseline) if order=='min' else (value>baseline)) else 'worse'

def compare_scenarios(app_path,files,cases,*,pairs=True,routes=None):
    """Compare one frozen local Python plan on detached table snapshots.
    Cases are (unique_id, caller-owned idle query_only SQLite connection).
    Connections stay open and unchanged; same ordinary evidence format.
    Trusted deterministic code only, no sandbox or cross-resource transaction.
    """
    sources=_cases(cases)
    require(type(files) in (list,tuple) and type(pairs)is bool,'expected source files and boolean pairs')
    first=freeze(sources[0][1],app_path,list(files),pairs=pairs,routes=copy.deepcopy(routes))
    common=copy.deepcopy(_common(first));tables=module(common['app']).tables
    expected_schema=_schema(first['base']);plan_pin=digest(common)
    captured=[];state_bytes=0
    for i,(name,db) in enumerate(sources):
        base,revision=(first['base'],first['revision']) if i==0 else _capture(db,tables)
        require(_num(revision),'invalid scenario revision')
        require(_schema(base)==expected_schema,'scenario table schema differs')
        state_bytes+=len(encode(dict(base=base,revision=revision)))
        require(state_bytes<=MAX_STATES,'scenario state budget exceeded')
        captured.append((name,base,revision))
    # All snapshots captured and sources pinned; no connection access during evaluation.
    evaluated=[];bundle_bytes=0;contract=None
    for name,base,revision in captured:
        frozen=dict(**copy.deepcopy(common),base=base,revision=revision)
        bundle=evaluate(frozen);pin=digest(bundle)
        size=len(encode(bundle));require(size<=MAX_CASE_EVIDENCE,'scenario case exceeds ordinary 8 MiB evidence limit')
        bundle_bytes+=size;require(bundle_bytes<=MAX_REPORT,'scenario evidence budget exceeded')
        quotes=[quote(v) for v in bundle['variants']]
        _raw(quotes)
        metric,order,maximum=bundle['metric'],bundle['order'],bundle.get('maximum',{})
        require(type(metric)is str and metric and order in ('min','max'),'invalid scenario metric or order')
        identity=(metric,order,maximum,tuple(tuple(v['path'])for v in bundle['variants']))
        if contract is None:contract=identity
        else:require(identity==contract,'scenario route or scoring contract changed')
        evaluated.append(dict(id=name,revision=revision,basePin=digest(base),pin=pin,evidence=bundle,quotes=quotes))
    metric,order,maximum,paths=contract
    rows=[]
    for index,path in enumerate(paths):
        entries=[]
        for c in evaluated:
            q=c['quotes'][index];current=c['quotes'][0];value,baseline=q[metric],current[metric]
            entries.append(dict(id=c['id'],value=value,baseline=baseline,relation=_relation(value,baseline,order),
                feasible=q['ok'],changed=bool(q['changed']),changedRows=q['changed'],eligible=q['ok_for_adoption'],
                constraintViolations=[k for k,n in maximum.items() if q[k]>n]))
        better=sum(e['relation']=='better' for e in entries);equal=sum(e['relation']=='equal' for e in entries);worse=sum(e['relation']=='worse' for e in entries)
        feasible=sum(e['feasible'] for e in entries);changed=sum(e['changed'] for e in entries);eligible=sum(e['eligible'] for e in entries)
        uniform=feasible==len(entries)
        rows.append(dict(index=index,strategy='+'.join(path)or 'current',cases=entries,better=better,equal=equal,worse=worse,
            feasible=feasible,changed=changed,eligible=eligible,uniformlyFeasible=uniform,
            improvesWithoutRegression=index>0 and uniform and better>0 and worse==0))
    report=dict(schema='compose.sqlite.scenarios/1',planPin=plan_pin,metric=metric,order=order,cases=evaluated,rows=rows)
    result=dict(**report,pin=digest(report))
    require(len(encode(result))<=MAX_REPORT,'scenario report budget exceeded')
    return result

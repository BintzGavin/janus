"""Only temporary local installs and app-owned test copies. No services or dependencies."""
import hashlib,json,os,subprocess,shutil,time,sys,tempfile,zipfile,sqlite3
from pathlib import Path
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text())
def size(p):return sum(x.stat().st_size for x in p.rglob('*')if x.is_file())
def run(*a,bucket=None,fail=False):
    cmd=list(map(str,a))
    t=time.perf_counter()
    v=subprocess.run(cmd,cwd=twd,capture_output=True,timeout=30)
    wall=round(1000*(time.perf_counter()-t),2)
    if fail:
        assert v.returncode!=0 and not v.stdout,(cmd,v)
        return v.stderr.decode().strip()
    assert v.returncode==0,(cmd,v.stderr[:480])
    if bucket is not None:
        steps.setdefault(bucket,[]).append(dict(argv=cmd,commandBytes=len((' '.join(cmd)+'\n').encode()),stdout=len(v.stdout),stderr=len(v.stderr),wallMs=wall))
    return json.loads(v.stdout)
def install(v,op,*args,bucket='software'):
    return run('python3','-BS','rc'+str(v)+'.pyz',op,*args,bucket=bucket)
def comp(*args,p='local',**kw):return run(p+'/current/janus','compose',*args,**kw)
def version(p):return run(p+'/current/janus','version')['version']
def legacy(p):
    def cli(*args):return run(p+'/current/janus',*args,bucket='ordinary-'+p)
    d=p+'-paint'
    cli('register',d,'paint/spec.json','paint/seed.json')
    r=cli('review',d,'paint/choices.json','grams','min')
    assert r['winner']==1
    id=r['id']
    cli('approve',d,id,1)
    h=cli('inspect',d,id)
    assert h['adopt']['state']['palette'][0]['grams']==250
    cli('undo',d,id)
    done=cli('inspect',d,id)
    assert done['undo']['parent']==h['adopt']['id']and done['undo']['state']['palette'][0]['grams']==600
    return done
def starter(kind,full):
    tag=kind+('2'if full else'1')
    cfg=tag+'/project.json'
    def call(*args):return comp(*args,*(['--full']if full else[]),bucket=tag)
    r=call('start',kind,tag)
    id=r['id']
    i=6 if kind=='json'else 4
    if not full:
        if kind=='json':
            assert r['rows'][4][-1]==2 and r['rows'][2][4]==3720 and r['maximum']==dict(peak=4600)
            assert r['winner']==2
        else:assert r['maximum']==dict(overtime=90)and r['winner']==4
    d=call('diff',cfg,id,i)
    assert d['pin']==r['pin']
    a=call('approve',cfg,id,i,'first')
    assert a==call('recover',cfg,id,'adopt','first')
    doc=Path(load(twd/cfg)['file'])
    if kind=='json':
        assert load(doc)['starts']==d['draft'] and d['metrics']['bill']==71731
    else:
        assert d['scores']['cost']==252
        db=sqlite3.connect(doc)
        assert [list(x)for x in db.execute('SELECT * FROM route ORDER BY id')]==[x[3]for x in d['patch']]
        db.close()
    return dict(id=id,pin=r['pin'],event=a['id'],path=str(doc.relative_to(twd)),hash=sha(doc),choice=i,project=cfg)
def finish(h,full):
    cfg=h['project']
    tag=cfg.split('/')[0]
    flags=['--full']if full else[]
    assert comp('recover',cfg,h['id'],'adopt','first')['id']==h['event']
    assert comp('replay',cfg,h['id'])['pin']==h['pin']
    u=comp('undo',cfg,h['id'],'reverse','first',*flags,bucket=tag)
    assert u['parent']==h['event']
    assert comp('recover',cfg,h['id'],'undo','reverse')['id']==u['id']
    doc=twd/h['path']
    b=comp('export',cfg,h['id'])
    if doc.suffix=='.json':
        data=load(doc);del data['_janus']
        assert data==dict(b['spec']['base'],revision=2)
    else:
        db=sqlite3.connect(doc)
        for table,x in b['base'].items():
            assert [list(r)for r in db.execute(f'SELECT * FROM "{table}" ORDER BY 1')]==x['rows']
        assert db.execute('SELECT revision FROM epoch').fetchone()==(2,)
        db.close()
    h.update(reversal=u['id'],after=sha(doc))
def ordinary(kind):
    root=kind+'3'
    shutil.copytree(twd/(kind+'1'),twd/root)
    d=twd/root
    if kind=='json':
        file=root+'/copy.json'
        data=load(d/'state.json')
        del data['_janus']
        (twd/file).write_text(json.dumps(data))
    else:
        file=root+'/copy.db'
        db=sqlite3.connect(twd/file)
        seed=sqlite3.connect(d/'state.db')
        for table in ('epoch','calls','technicians','route'):
            db.execute(seed.execute('SELECT sql FROM sqlite_schema WHERE name=?',(table,)).fetchone()[0])
            for row in seed.execute('SELECT * FROM '+table):
                db.execute(f"INSERT INTO {table} VALUES("+','.join('?'*len(row))+')',row)
        db.commit();db.close();seed.close()
    x=[kind,file,root+'/plan.json']
    before=sha(twd/file)
    preview=comp('preview',*x,bucket=kind+'-existing')
    assert before==sha(twd/file)
    cfg=root+'/config.json'
    owner=comp('init',*x,cfg,bucket=kind+'-existing')['owner']
    r=comp('compare',cfg,bucket=kind+'-existing')
    assert preview['pin']==r['pin']
    duplicate=root+'/second.json'
    before=sha(twd/file)
    assert comp('attach',*x,duplicate,owner)['owner']==owner
    assert comp('history',duplicate)[0]['id']==r['id']
    assert before==sha(twd/file)
    nextReview=comp('compare',cfg)
    assert len(nextReview['reused'])==len(r['rows'])
    return dict(owner=owner,preview=r['pin'],attachUnchanged=True,reused=nextReview['reused'])
if __name__=='__main__':
    prior,out=map(Path,sys.argv[1:])
    assert sha(prior)=='44cb0b9b8beb49c3afb04658276e1482c9a9e1fac68e522f0340b557e15ecbdf'
    steps={}
    with tempfile.TemporaryDirectory()as root:
        twd=Path(root)
        with zipfile.ZipFile(prior)as z:(twd/'rc13.pyz').write_bytes(z.read('JanusLocal/janus-0.2.0-rc.13.pyz'))
        shutil.copyfile('janus-0.2.0-rc.14.pyz',twd/'rc14.pyz')
        shutil.copytree('examples/paint',twd/'paint')
        stats={}
        for v,p in ((13,'local'),(14,'fresh')):
            response=install(v,'install',p,bucket='install'+str(v))
            assert version(p).endswith('.'+str(v))
            installed=twd/p/'current'
            assert response['stream']['default']=='sdk'
            for name in ('peer','clients','keys'):assert not (installed/name).exists()
            stats[v]=dict(installerBytes=(twd/f'rc{v}.pyz').stat().st_size,installedBytes=size(installed),defaultRoute=response['stream']['default'])
        original=legacy('local')
        new=legacy('fresh')
        assert original['quotes']==new['quotes'] and original['undo']['state']==new['undo']['state']
        originalHash=sha(twd/'local-paint/app.json')
        install(14,'update','local')
        assert run('local/current/janus','inspect','local-paint',original['id'])==original
        assert not (twd/'local/current/peer').exists()
        records=[starter(k,f)for k in ('json','sqlite')for f in (False,True)]
        for h,g in zip(records[::2],records[1::2]):assert h['pin']==g['pin']
        for v in (13,14):
            install(14,'rollback'if v==13 else 'update','local')
            assert version('local').endswith('.'+str(v))
            assert all(sha(twd/h['path'])==h['hash']for h in records)
            assert sha(twd/'local-paint/app.json')==originalHash
        for h in records:finish(h,h['project'].split('/')[0].endswith('2'))
        apps={k:ordinary(k)for k in ('json','sqlite')}
        for v,p in ((13,'clean'),(14,'fresh')):
            if v==13:install(13,'install',p,bucket='baseline-preparation')
            install(v,'uninstall',p,p+'-offline',bucket='uninstall'+str(v))
            assert not (twd/p).exists() and version(p+'-offline').endswith('.'+str(v))
        install(14,'uninstall','local','retired')
        assert all(sha(twd/h['path'])==h['after']for h in records)
        assert sha(twd/'local-paint/app.json')==originalHash
        install(14,'install','local',bucket='restore')
        for h in records:
            assert comp('recover',h['project'],h['id'],'undo','reverse')['id']==h['reversal']
        assert run('local/current/janus','inspect','local-paint',original['id'])==original
        totals={k:[len(v),sum(x['commandBytes']for x in v),sum(x['stdout']for x in v),round(sum(x['wallMs']for x in v),2)]for k,v in steps.items()}
        result=dict(steps=steps,totals=totals,columns=['actions','commandBytes','stdoutBytes','wallMs'],stats=stats,records=records,ordinaryApps=apps,
                    priorPaint=dict(id=original['id'],event=original['adopt']['id'],undo=original['undo']['id'],sha256=originalHash),
                    inputs=[sha(twd/f'rc{v}.pyz')for v in (13,14)],transitions='installed 13 and 14, update 13 to 14, rollback to 13, update to 14, retire, reinstall, recover')
        out.write_text(json.dumps(result,indent=2)+'\n')
        print(stats,totals)

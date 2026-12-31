"""A charge assignment is one vehicle-hour. This app only stages a local dispatch sheet."""

def rows(db,sql):
    c=db.execute(sql)
    return [dict(zip([d[0]for d in c.description],r))for r in c]

def view(db):
    rev,active=db.execute('SELECT revision,policy FROM depot').fetchone()
    return dict(revision=rev,active=active,
                vans=rows(db,'SELECT * FROM vans ORDER BY name'),
                grid=rows(db,'SELECT * FROM grid ORDER BY hour'),
                pending=rows(db,'SELECT * FROM schedule ORDER BY hour,van'))

def quote(db,choice):
    s=view(db)
    p=choice['policy']
    free={r['hour']:r['capacity']for r in s['grid']}
    cost=missing=0
    steps=[]
    # Tariff prioritizes large packs. Reserve books early departures first at their cheapest hours.
    vans=sorted(s['vans'],key=lambda v:-v['hours']if p=='tariff'else v['leave'])
    for van in vans:
        hours=[r for r in s['grid']if r['hour']<=van['leave']and free[r['hour']]]
        if p!='departure':hours.sort(key=lambda r:r['cents'])
        chosen=hours[:van['hours']]
        for row in chosen:
            free[row['hour']]-=1
            cost+=row['cents']
        missing+=van['hours']-len(chosen)
        steps.append(dict(van=van['name'],hours=sorted(r['hour']for r in chosen)))
    return dict(ok=missing==0 and not s['pending'],cost=cost,missing=missing,steps=steps)

def apply(db,choice):
    q=quote(db,choice)
    if not q['ok']:raise ValueError('dispatch cannot cover all departures')
    db.execute('INSERT INTO prior SELECT revision+1,policy FROM depot')
    db.execute('UPDATE depot SET revision=revision+1,policy=?',(choice['policy'],))
    db.executemany('INSERT INTO schedule VALUES(?,?)',[(r['van'],h)for r in q['steps']for h in r['hours']])

def undo(db):
    prior=db.execute('SELECT policy FROM prior WHERE at_rev=(SELECT revision FROM depot)').fetchone()
    if not prior:raise ValueError('no current unsent schedule')
    db.execute('DELETE FROM schedule')
    db.execute('DELETE FROM prior WHERE at_rev=(SELECT revision FROM depot)')
    db.execute('UPDATE depot SET policy=?,revision=revision+1',prior)

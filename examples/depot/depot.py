from pathlib import Path
import sqlite3,sys
from contextlib import closing

def seed(path):
    if Path(path).exists():raise ValueError('use a fresh seed path')
    with closing(sqlite3.connect(path))as db:
        db.executescript("""
        BEGIN;
        CREATE TABLE depot(revision INTEGER,policy TEXT);
        INSERT INTO depot VALUES(8,'departure');
        CREATE TABLE grid(hour INTEGER PRIMARY KEY,capacity INTEGER,cents INTEGER);
        INSERT INTO grid VALUES(1,2,20),(2,2,14),(3,2,4),(4,2,2),(5,1,1);
        CREATE TABLE vans(name TEXT PRIMARY KEY,hours INTEGER,leave INTEGER);
        INSERT INTO vans VALUES('Early',2,2),('Local',3,4),('Late',2,5);
        CREATE TABLE schedule(van TEXT,hour INTEGER,PRIMARY KEY(van,hour));
        CREATE TABLE prior(at_rev INTEGER PRIMARY KEY,policy TEXT);
        COMMIT;
        """)
def service(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=rw',uri=True))as db,db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT count(*) FROM schedule').fetchone()[0]:raise ValueError('review committed dispatch first')
        db.execute('UPDATE grid SET capacity=1 WHERE hour=2')
        db.execute('UPDATE depot SET revision=revision+1')
if __name__=='__main__':
    {'seed':seed,'service':service}[sys.argv[1]](sys.argv[2])

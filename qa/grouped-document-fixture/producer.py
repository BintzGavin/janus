import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'sdk'))
from janus_document import JSONFileStore
from janus_storage_handler import serve_executable_storage
store=JSONFileStore(sys.argv[1]);mode=sys.argv[2]
def commit(prior,next):
    ok=store.commit(prior,next)
    if ok and mode=='lost' and next['state']['revision']>prior['state']['revision']:
        os._exit(91)
    return ok
serve_executable_storage(read=store.read,commit=commit)

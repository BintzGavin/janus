"""Private Janus service SDK. Package name proposed, no registry dependency."""
from pathlib import Path as _Path
import json as _json
from .janus_service import ServiceLost, attach, bind_sqlite, listen

__version__ = '0.2.0rc10+bridge.1'
__all__ = ['client', 'attach', 'ServiceLost', 'bind_sqlite', 'listen']

def client(target, *, expected_owner):
    """Open a trusted, pinned RC10 socket. Keep the expected owner separately."""
    if isinstance(target,(str,_Path)):
        target=_json.loads(_Path(target).read_bytes())
    if (type(target) is not dict or set(target)!={'schema','socket','owner'}
        or target['schema']!='janus.target/1' or type(target['socket']) is not str
        or type(expected_owner) is not str or not expected_owner or target['owner']!=expected_owner):
        raise ValueError('expected a socket target and the original owner')
    return attach(target['socket'],expected_owner)

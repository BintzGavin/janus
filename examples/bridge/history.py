"""Read a service history using only the installed private wheel."""
import json, sys
from pathlib import Path

clients, target, owner = sys.argv[1:]
wheel = Path(clients).resolve() / 'swirlcreative_janus_local-0.2.0rc10+bridge.1-py3-none-any.whl'
if not wheel.is_file():
    raise SystemExit("Enable the RC11 clients for this installation first.")
sys.path.insert(0, str(wheel))
import swirlcreative_janus_local as sdk
if not sdk.__file__.startswith(str(wheel) + '/'):
    raise SystemExit("Unexpected Python module. Start an isolated interpreter.")
with sdk.client(target, expected_owner=owner) as session:
    print(json.dumps(session.history()))

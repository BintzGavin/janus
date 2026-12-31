"""List saved recommendations without writing. No automatic replay."""
import json, subprocess, sys
from pathlib import Path

kit, target, owner = sys.argv[1:]
cmd = [Path(kit).resolve() / 'janus', 'stream', target, owner, '--prefer-pipe']
with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
    try:
        if json.loads(proc.stdout.readline()) != {'ready': True}:
            raise RuntimeError('Owner handshake failed')
        for op in ['state', 'history']:
            proc.stdin.write(json.dumps({'op': op, 'args': []}) + '\n')
            proc.stdin.flush()
            reply = json.loads(proc.stdout.readline())
            if 'error' in reply:
                raise RuntimeError(reply['error'])
            if op == 'state':
                print('Revision', reply['result']['revision'])
            else:
                for row in reply['result']:
                    print(row['id'], row['displayStatus'], row['winner'])
    finally:
        proc.stdin.close()
if proc.returncode:
    raise SystemExit(proc.returncode)

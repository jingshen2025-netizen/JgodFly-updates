import json, sys, time
from datetime import datetime, timezone
from pathlib import Path
import psutil

root_pid = int(sys.argv[1])
output = Path(sys.argv[2])
end = time.monotonic() + 180
previous = set()

def emit(event):
    line = json.dumps({'at': datetime.now(timezone.utc).isoformat(), **event}, ensure_ascii=False)
    with output.open('a', encoding='utf-8') as f:
        f.write(line + '\n')
    print(line, flush=True)

emit({'event': 'PROCESS_MONITOR_READY', 'rootPid': root_pid})
while time.monotonic() < end:
    try:
        root = psutil.Process(root_pid)
        monitored = {root_pid} | {p.pid for p in root.children(recursive=True)}
    except psutil.Error:
        emit({'event': 'ROOT_EXITED'})
        break
    current = set()
    try:
        connections = psutil.net_connections(kind='inet')
    except psutil.Error:
        connections = []
    for c in connections:
        if c.pid not in monitored or not c.raddr:
            continue
        key = (c.pid, c.raddr.ip, c.raddr.port, c.type.name)
        current.add(key)
        if key not in previous:
            emit({'event': 'CONNECTION', 'pid': c.pid, 'remoteIp': c.raddr.ip, 'remotePort': c.raddr.port, 'transport': c.type.name, 'state': c.status})
    previous = current
    time.sleep(0.4)
emit({'event': 'PROCESS_MONITOR_STOPPED'})

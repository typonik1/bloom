import json
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile
import zipfile
from urllib.request import urlopen, Request
import socket

root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temp:
    with zipfile.ZipFile(root/"artifacts/BLOOM.zip") as z:
        z.extractall(temp)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    env={k:v for k,v in os.environ.items() if k not in
         ("BOT_TOKEN","SERVER_PORT","SUBSCRIBE_ON_START","DB_PATH","OWNER_ID","PUBLIC_URL","WEBHOOK_SECRET",
          "DATABASE_URL","REQUIRE_POSTGRES","ADMIN_MODE")}
    env.update(PYTHONPATH=os.pathsep.join(filter(None,(str(root/".deps"),env.get("PYTHONPATH")))),PORT=str(port))
    proc=subprocess.Popen([sys.executable,"main.py"],cwd=temp,env=env,stdout=subprocess.PIPE)
    try:
        base=f"http://127.0.0.1:{port}"
        for attempt in range(50):
            if proc.poll() is not None: raise RuntimeError("Server exited")
            try:
                assert json.load(urlopen(base+"/health",timeout=1))["ok"]
                break
            except OSError:
                time.sleep(.1)
        assert b"BLOOM" in urlopen(base).read()
        req=Request(base+"/api",b'{"action":"state","role":"admin"}',{"Content-Type":"application/json"})
        data=json.load(urlopen(req))
        assert data["preview"] and not data["admin"] and len(data["services"])==32
        assert urlopen(base+"/bloom.jpg").read(2)==b"\xff\xd8"
        assert (Path(temp)/".data/bloom.sqlite").exists()
        print("ZIP: HTTP 200, preview only, 32 services, image OK")
    finally:
        proc.terminate()
        proc.wait(timeout=5)

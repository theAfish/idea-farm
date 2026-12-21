"""Temporary local model endpoint and simulated CLI. No upstream provider."""

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ideafarm import launch, save_profile
from init import ROOT, create

seen = []


class Provider(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/api/v1/chat/completions"
        assert self.headers["Authorization"] == "Bearer synthetic-local-key"
        assert data["model"] == "sandbox-test"
        seen.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b"data: abc\n\ndata: [DONE]\n\n")


server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
threading.Thread(target=server.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    os.environ.update(
        IDEA_FARM_AGENTS=str(root / "agents"),
        IDEA_FARM_LAB_URL=f"http://127.0.0.1:{server.server_port}/api/v1",
        IDEA_FARM_LAB_KEY="synthetic-local-key",
        OUTSIDE_TEST="host-only",
    )
    field = create(root / "field")
    marker = root / "marker"
    marker.write_text("private")
    script = root / "agents" / "test" / "agent.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        r"""
import os,sys,subprocess,json,uuid,urllib.request,urllib.error
from pathlib import Path
assert not Path('MARKER').exists()
assert not Path('/home').exists() and not Path('/mnt/d').exists() and not Path('/session').exists()
assert not os.environ.get('OUTSIDE_TEST')
assert 'IDEA_FARM_LAB_KEY' not in os.environ
assert sys.argv[1]==os.environ["IDEA_FARM_PROMPT"] and "AGENTS.md" in sys.argv[1]
assert not os.access('/project/task.json',os.W_OK)
assert Path('/project/data/test').read_text()=='dev'
api=os.environ['OPENAI_BASE_URL']
for path in ['/models','/chat/completions']:
    req=urllib.request.Request(api+path,data=b'{"model":"ignored","messages":[]}',headers={"Authorization":"Bearer dummy","Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=10) as response:
            assert path=='/chat/completions' and b'[DONE]' in response.read()
    except urllib.error.HTTPError as err:
        assert path=="/models" and err.code==403
run='managed-'+uuid.uuid4().hex[:7]
source=Path("ideas")/run
source.mkdir()
(source/'text').write_text('field')
subprocess.run(["python","../engine/submit.py","--name",run,"--idea",run],check=True)
assert json.loads((Path("runs")/run/"report.json").read_text())["metrics"]["size"]==5
print("inside sandbox verified")
""".replace("MARKER", str(marker))
    )
    (field / "data/test").write_text("dev")
    task = json.loads((field / "task.json").read_text())
    task.update(goal="test", metrics={"size": "count"}, approved=True, gpu=False, max_jobs=1)
    (field / "task.json").write_text(json.dumps(task))
    (field / "engine/evaluate.py").write_text("""def evaluate(candidate, output, task):
    from pathlib import Path
    assert not Path("/opt/harness").exists()
    assert not Path("/run/idea-model.sock").exists()
    return {"metrics":{"size":len((candidate/"text").read_text())}}""")
    (field / "launch.sh").write_text("exit 99")
    save_profile(
        field,
        {
            "kind": "command",
            "name": "local",
            "bundle": "test",
            "command": ["python", "/opt/harness/agent.py", "{prompt}"],
            "provider": "LAB",
            "model": "sandbox-test",
        },
    )
    assert launch(field, ["check-isolation"]) == 0 and seen == []
    for i in range(2):
        assert launch(field, ["auto"]) == 0
    assert len(seen) == 2
    model, inputs, judge = (root / d for d in ("model", "inputs", "judge"))
    for folder in (model, inputs, judge):
        folder.mkdir()
    (inputs / "x").write_text("3")
    (judge / "label").write_text("4")
    (model / "predict.py").write_text("""
from pathlib import Path
assert not Path('/judge').exists() and not Path('/project').exists()
print(int(Path('/inputs/x').read_text())+1)
""")
    (judge / "score.py").write_text("""
import json
from pathlib import Path
assert not Path('/model').exists() and not Path('/inputs').exists()
print(json.dumps({'metrics':{'ok':int(input()==Path('label').read_text())},'discard':True}))
""")
    result = subprocess.check_output(
        [
            sys.executable,
            "-B",
            str(ROOT / "ideafarm.py"),
            "blind",
            str(model),
            "--inputs",
            str(inputs),
            "--judge",
            str(judge),
        ]
    )
    assert json.loads(result) == {"metrics": {"ok": 1}}
    print("PASS sandbox, proxy, two rounds, separate prediction and scoring")
server.shutdown()

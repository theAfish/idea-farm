"""Submit one experiment to this session; this never starts a host shell."""

import json
import sys
import time
import uuid
from pathlib import Path

if sys.argv[1:] in (["--help"], ["-h"]):
    # argparse exits before any dataset access or training. Do not enqueue a help request.
    from run import main

    main()
    sys.exit(0)

q = Path("/project/exchange")
key = uuid.uuid4().hex
request = q / (key + ".new")
reply = q / (key + ".reply")
request.write_text(json.dumps(sys.argv[1:]), encoding="utf8")
request.replace(request.with_suffix(".job"))
print("Queued", key, flush=True)
while not reply.is_file():
    time.sleep(0.3)
data = json.loads(reply.read_text(encoding="utf8"))
reply.unlink()
print(data["output"])
sys.exit(data["exit"])

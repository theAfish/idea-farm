"""Runs inside the field. The only optional connection is to the model gateway."""

import http.client
import json
import os
import select
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
from pathlib import Path


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as upstream:
            upstream.connect("/run/idea-model.sock")
            streams = (self.request, upstream)
            while True:
                readable, _, _ = select.select(streams, [], [], 330)
                if not readable:
                    return
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    (upstream if source is self.request else self.request).sendall(data)


def model_access():
    relay = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Relay)
    relay.daemon_threads = True
    threading.Thread(target=relay.serve_forever, daemon=True).start()
    host, port = relay.server_address
    # Exercise the socket without sending a model request.
    check = http.client.HTTPConnection(host, port, timeout=5)
    check.request("POST", "/probe", body=b"{}")
    response = check.getresponse()
    response.read()
    if response.status != 403:
        sys.exit("Model gateway check failed")
    check.close()
    base = f"http://{host}:{port}"
    os.environ.update(
        OPENAI_BASE_URL=base + "/v1",
        OPENAI_API_KEY="farm-local",
        ANTHROPIC_BASE_URL=base,
        ANTHROPIC_API_KEY="farm-local",
    )
    return base + "/v1"


def main():
    mode, raw, prompt = sys.argv[1:]
    profile = json.loads(raw)
    subprocess.run(["/usr/bin/python3", "-I", "-B", "/opt/agent_probe.py", "managed"], check=True)
    base = model_access() if profile.get("provider") else ""
    model = profile.get("model", "")
    os.environ.update(IDEA_FARM_PROMPT=prompt, IDEA_FARM_MODEL=model)
    if model:
        os.environ["OPENAI_MODEL"] = model
        os.environ["ANTHROPIC_MODEL"] = model
    cmd = [
        s.replace("{base_url}", base).replace("{model}", model).replace("{prompt}", prompt)
        for s in profile["command"]
    ]
    if not shutil.which(cmd[0]):
        sys.exit("Executable missing from sandbox: " + cmd[0])
    for arg in cmd[1:]:
        if arg.startswith("/opt/harness/") and not Path(arg).exists():
            sys.exit("Missing program file: " + arg)
    print("Managed harness ready. Network: " + ("model proxy only" if base else "offline"), flush=True)
    if mode == "check-isolation":
        return 0
    if profile.get("stdin"):
        return subprocess.run(cmd, check=False, input=(prompt + "\n").encode()).returncode
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())

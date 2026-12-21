"""Local Idea Farm management UI. Only execute experiments through the existing launcher."""

import argparse
import ast
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import ideafarm
import init
from runtime import harness

WEB = init.ROOT / "web"
RUN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")
FIELD = re.compile("f-[0-9a-f]{12}")


def require(cond, message):
    if not cond:
        raise ValueError(message)


def real(p):
    try:
        st = p.lstat()
        return not (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 1024)
    except OSError:
        return False


def read(path, fallback=None):
    try:
        if real(path) and stat.S_ISREG(path.stat().st_mode) and path.stat().st_size < 4_000_000:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            json.dumps(value, allow_nan=False)
            return value
    except (OSError, ValueError, RecursionError):
        pass
    return fallback


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uuid.uuid4().hex)
    tmp.write_text(
        obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf8",
    )
    tmp.replace(path)


def runfiles(root):
    require(real(root) and root.is_dir(), "找不到候选快照")
    names = []
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            p = Path(directory) / name
            require(real(p) and (p.is_file() or p.is_dir()), "候选包含链接或特殊文件")
            if p.is_file():
                names.append(p.relative_to(root).as_posix())
    return sorted(names)


def connected(field):
    try:
        return time.time() - (field / ".farm/mcp.active").stat().st_mtime < 15
    except FileNotFoundError:
        return False


def history(field, active=False):
    runs = []
    for d in (field / "lab/runs").iterdir():
        if not RUN.fullmatch(d.name) or not real(d) or not d.is_dir():
            continue
        report = read(d / "report.json", {})
        if not isinstance(report, dict):
            report = {}
        protocol = read(d / "protocol.json", {})
        if not isinstance(protocol, dict):
            protocol = {}
        config = protocol.get("task", {})
        stage = config.get("stage", {}) if isinstance(config, dict) else {}
        if not isinstance(stage, dict):
            stage = {}
        metrics = report.get("metrics")
        curve = read(d / "curve.json", [])
        point = curve[-1] if isinstance(curve, list) and curve and isinstance(curve[-1], dict) else {}
        attempt = read(field / ".farm/attempts" / (d.name + ".json"), {})
        status = "done" if isinstance(metrics, dict) else "incomplete"
        if attempt.get("code"):
            status = "failed"
        elif active and attempt and "end" not in attempt:
            status = "running"
        runs.append(
            {
                "id": d.name,
                "time": attempt.get("end", d.stat().st_mtime),
                "stage": attempt.get("stage", stage.get("id", 1)),
                "hypothesis": protocol.get("hypothesis", ""),
                "base": stage.get("base"),
                "idea": protocol.get("idea"),
                "status": status,
                "error": attempt.get("error"),
                "metrics": metrics if isinstance(metrics, dict) else {},
                "step": point.get("step"),
                "verified": report.get("equivalence_checked") is True,
            }
        )
    return sorted(runs, key=lambda x: x["time"])


def text(value, size=4000):
    require(isinstance(value, str) and len(value) <= size, "请检查输入内容或长度")
    return value.strip()


def number(n, limit):
    require(type(n) is int and 1 <= n <= limit, f"请输入 1 到 {limit} 的整数")
    return n


def ready(task, code):
    require(task.get("goal", "").strip() and task.get("metrics"), "请先设置研究目标和指标")
    require(
        all(isinstance(v, str) and v.strip() for v in task["metrics"].values()),
        "请说明每个指标的判定方法",
    )
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise ValueError(f"评测程序第 {e.lineno} 行语法错误") from e
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    require("evaluate" in names, "请在评测程序中实现 evaluate(candidate, output, task)")
    if task.get("stage", {}).get("locked"):
        require("verify" in names, "锁定阶段需要 verify(reference, candidate, output, task) 返回 True")


class Farm:
    def __init__(self, root, archive=None):
        self.root = root.resolve()
        require(self.root != init.ROOT and init.ROOT not in self.root.parents, "请将田放在仓库之外")
        require(
            not any((p / "task.json").exists() for p in [self.root, *self.root.parents]),
            "请勿嵌套研究田",
        )
        self.root.mkdir(parents=True, exist_ok=True)
        self.archive = archive
        self.lock = threading.RLock()
        self.active = {}
        self.paused = set()
        self.running = False

    def field(self, key):
        require(isinstance(key, str) and FIELD.fullmatch(key), "只读档案或未知研究田")
        folder = self.root / key
        require(real(folder) and folder.is_dir() and (folder / ".farm/managed").exists(), "找不到研究田")
        return folder

    def new(self, name):
        name = text(name, 70)
        require(name, "请填写研究田名称")
        key = "f-" + uuid.uuid4().hex[:12]
        f = init.create(self.root / key)
        if (self.root / harness.PROFILE).exists():
            ideafarm.save_profile(f, harness.load(self.root))
        task = read(f / "task.json")
        task.update(
            name=name, stage={"id": 1, "title": "阶段 1", "base": "", "locked": False, "editable": []}
        )
        write(f / "task.json", task)
        write(f / ".farm/managed", str(time.time()))
        return key

    def files(self, f):
        return [
            {"name": p.name, "size": p.stat().st_size, "kind": kind}
            for kind in ("data", "references")
            for p in sorted((f / kind).iterdir())
            if real(p) and p.is_file()
        ]

    def view(self, f):
        t = read(f / "task.json")
        a = f / ".farm"
        stages = [read(p) for p in sorted((a / "stages").glob("*/task.json"))] + [t]
        jobs = []
        for p in sorted((a / "jobs").glob("*.json"), reverse=True):
            j = read(p)
            if j:
                if j["status"] in ("running", "queued") and f.name not in self.active:
                    j["status"] = "interrupted"
                jobs.append(j)
        mcp = connected(f)
        try:
            agent = harness.summary(harness.load(f))
        except (OSError, ValueError):
            agent = None
        data = {
            "id": f.name,
            "mcp": mcp,
            "agent": agent,
            "name": t["name"],
            "task": t,
            "archive": False,
            "stages": [
                {
                    **s["stage"],
                    "goal": s["goal"],
                    "metrics": s["metrics"],
                    "constraints": s["constraints"],
                }
                for s in stages
            ],
            "runs": history(f, mcp or f.name in self.active),
            "files": self.files(f),
            "jobs": jobs,
            "active": self.active.get(f.name),
            "paused": f.name in self.paused,
        }
        return data

    def snapshot(self):
        fields = [
            self.view(self.field(f.name))
            for f in sorted(self.root.glob("f-*"), key=lambda p: p.name)
            if FIELD.fullmatch(f.name) and real(f) and (f / ".farm/managed").is_file()
        ]
        if self.archive:
            fields.append(self.archive)
        return {"fields": fields, "busy": self.running, "root": str(self.root)}

    def draft(self, f):
        require(f.name not in self.active, "本田在批次中，暂不可编辑")
        task = read(f / "task.json")
        require(not task["approved"], "该阶段已封存，请新增阶段")
        return task

    def save(self, f, payload):
        task = self.draft(f)
        require(payload["stage"] == task["stage"]["id"], "阶段已切换，请刷新")
        metrics = {}
        for item in payload["metrics"]:
            k = text(item[0], 100)
            require(k and k not in metrics, "指标名不能为空或重复")
            metrics[k] = text(item[1])
        task.update(
            goal=text(payload["goal"], 20000),
            metrics=metrics,
            constraints=[text(s) for s in payload["constraints"] if s.strip()],
            gpu=payload["gpu"] is True,
            max_jobs=number(payload["max_jobs"], 10000),
            job_seconds=number(payload["job_seconds"], 604800),
        )
        task["stage"]["title"] = text(payload["title"], 80) or f"阶段 {task['stage']['id']}"
        code = text(payload["code"], 500000)
        write(f / "engine/evaluate.py", code + "\n")
        write(f / "task.json", task)

    def source(self, f, run):
        require(RUN.fullmatch(run or ""), "请选择起点")
        d = f / "lab/runs" / run
        require(
            real(d) and any(r["id"] == run and r["status"] == "done" for r in history(f)),
            "请选择完成的实验",
        )
        return runfiles(d / "candidate")

    def advance(self, f, p):
        require(f.name not in self.active, "请在批次结束后切换阶段")
        require(not connected(f), "请先关闭外部 MCP 提交连接")
        task = read(f / "task.json")
        i = task["stage"]["id"]
        require(p["stage"] == i and task["approved"], "请先完成当前阶段或刷新页面")
        title = text(p["title"], 80)
        require(title, "请填写新阶段名称")
        base = p.get("base", "")
        files = self.source(f, base) if base else []
        locked = p.get("locked") is True
        allowed = sorted(set(p.get("editable", []))) if locked else []
        if locked:
            require(
                allowed and set(allowed) < set(files), "请至少保留一个冻结文件，并指定允许改动的文件"
            )
        dest = f / ".farm/stages" / f"{i:06d}"
        write(dest / "task.json", task)
        write(dest / "evaluate.py", (f / "engine/evaluate.py").read_text(encoding="utf8"))
        write(dest / "files.json", self.files(f))
        task.update(
            stage={"id": i + 1, "title": title, "base": base, "locked": locked, "editable": allowed},
            approved=False,
            goal=text(p.get("goal", ""), 20000),
        )
        if not p.get("inherit"):
            task.update(metrics={}, constraints=[])
            write(
                f / "engine/evaluate.py",
                (init.ROOT / "runtime/engine/evaluate.py").read_text(encoding="utf8"),
            )
        write(f / "task.json", task)

    def launch(self, p):
        require(not self.running, "已有批次在运行")
        mode = p["mode"]
        require(mode in (*ideafarm.CHECKS, "auto", "test-queue"), "未知模式")
        rounds = number(p["rounds"], 100) if mode == "auto" else 1
        parallel = number(p["parallel"], 16)
        require(isinstance(p["ids"], list) and p["ids"], "请先选择研究田")
        fields = {}
        for key in p["ids"]:
            f = self.field(key)
            t = read(f / "task.json")
            if mode != "doctor":
                require(not connected(f), "请先关闭外部 MCP 提交连接")
            if mode in ("auto", "check-isolation"):
                require((f / harness.PROFILE).is_file(), t["name"] + " 尚未配置研究 Agent")
                harness.load(f)
            if mode not in ideafarm.CHECKS:
                require(p.get("confirm") is True, "需要明确批准")
                ready(t, (f / "engine/evaluate.py").read_text(encoding="utf8"))
            if mode == "test-queue":
                idea = p.get("idea", "")
                require(
                    RUN.fullmatch(idea) and (f / "lab/ideas" / idea).is_dir(),
                    "请提供本田已准备好的候选目录名",
                )
            fields[f] = t
        for f, t in fields.items():
            if mode not in ideafarm.CHECKS:
                t["approved"] = True
                write(f / "task.json", t)
        self.running = True
        self.paused.clear()
        self.active = {
            f.name: {"round": 0, "total": rounds, "mode": mode, "state": "queued"} for f in fields
        }
        threading.Thread(
            target=self.batch, args=(fields, rounds, parallel, mode, p.get("idea")), daemon=True
        ).start()

    def batch(self, fields, rounds, parallel, mode, idea):
        batch = uuid.uuid4().hex[:10]

        def execute(f, n):
            uid = f"{time.time_ns()}-{batch}"
            prefix = f"b{n:02d}-{batch}"
            job = {
                "id": uid,
                "mode": mode,
                "agent": harness.summary(harness.load(f))
                if mode in ("auto", "check-isolation")
                else None,
                "round": n,
                "total": rounds,
                "stage": fields[f]["stage"]["id"],
                "status": "running",
                "start": time.time(),
            }
            dest = f / ".farm/jobs" / (uid + ".json")
            args = [mode]
            if mode == "auto":
                args.append(
                    f"Round {n}/{rounds}. Review your field's current stage and ledger. Use {prefix}- as the run prefix. Record results before stopping."
                )
            elif mode == "test-queue":
                args += ["--name", prefix, "--idea", idea]
            with self.lock:
                if f.name in self.paused:
                    return 1
                self.active[f.name].update(round=n, state="running")
                write(dest, job)
            code = 1
            try:
                with dest.with_suffix(".log").open("xb") as log:
                    code = ideafarm.launch(f, args, log)
            except OSError as e:
                job["error"] = str(e)
            finally:
                with self.lock:
                    job.update(end=time.time(), status="ok" if code == 0 else "failed", code=code)
                    write(dest, job)
                    self.active[f.name].update(
                        state="finished" if code or n == rounds or f.name in self.paused else "queued"
                    )
            return code

        try:
            ideafarm.schedule(fields, rounds, parallel, execute)
        finally:
            with self.lock:
                self.active.clear()
                self.paused.clear()
                self.running = False

    def handle(self, route, p):
        if route == "validate-agent":
            return harness.validate(p["profile"])
        if route == "test-agent":
            # A fresh field keeps checks independent of research inputs. No harness command is executed.
            profile = harness.validate(p["profile"])
            with tempfile.TemporaryDirectory(dir=self.root) as work:
                scratch = init.create(Path(work) / "check")
                ideafarm.save_profile(scratch, profile)
                with tempfile.TemporaryFile() as log:
                    code = ideafarm.launch(scratch, ["check-isolation"], log)
                    log.seek(0)
                    return {"ok": code == 0, "log": log.read(16000).decode("utf8", "replace")}
        with self.lock:
            if route == "agent" and not p.get("id"):
                return {"profile": read(self.root / harness.PROFILE)}
            if route == "set-agent" and not p.get("id"):
                profile = harness.validate(p["profile"])
                ideafarm.save_profile(self.root, profile)
                return harness.summary(profile)
            if route == "state":
                return self.snapshot()
            if route == "create":
                return self.new(p["name"])
            if route == "launch":
                return self.launch(p)
            f = self.field(p["id"])
            if route == "agent":
                return {"profile": read(f / harness.PROFILE), "saved": read(self.root / harness.PROFILE)}
            if route == "set-agent":
                require(f.name not in self.active and not connected(f), "请先结束本田运行和提交连接")
                profile = harness.validate(p["profile"])
                ideafarm.save_profile(f, profile)
                if p.get("remember") is True:
                    ideafarm.save_profile(self.root, profile)
                return harness.summary(profile)
            if route == "mcp":
                task = read(f / "task.json")
                require(p["stage"] == task["stage"]["id"], "阶段已切换，请刷新")
                args = [str(init.ROOT / "ideafarm.py"), "mcp", str(f)]
                if p.get("submit") is True:
                    require(f.name not in self.active, "请等待本田批次结束")
                    ready(task, (f / "engine/evaluate.py").read_text(encoding="utf8"))
                    if not task["approved"]:
                        require(p.get("confirm") is True, "请先确认当前阶段与预算")
                        task["approved"] = True
                        write(f / "task.json", task)
                    args.append("--allow-submit")
                return {"mcpServers": {"idea-farm-" + f.name: {"command": sys.executable, "args": args}}}
            if route == "pause":
                require(f.name in self.active, "本批已结束")
                self.paused.add(f.name)
            elif route == "save":
                self.save(f, p)
            elif route == "advance":
                self.advance(f, p)
            elif route == "source":
                return self.source(f, p["run"])
            elif route == "config":
                tid = number(p["stage"], 999999)
                t = read(f / "task.json")
                if t["stage"]["id"] == tid:
                    return {
                        "code": (f / "engine/evaluate.py").read_text(encoding="utf8"),
                        "task": t,
                        "files": self.files(f),
                    }
                dest = f / ".farm/stages" / f"{tid:06d}"
                return {
                    "code": (dest / "evaluate.py").read_text(encoding="utf8"),
                    "task": read(dest / "task.json"),
                    "files": read(dest / "files.json"),
                }
            elif route == "log":
                require(re.fullmatch(r"[0-9]+-[a-f0-9]{10}", p["job"]), "无效记录")
                with (f / ".farm/jobs" / (p["job"] + ".log")).open("rb") as log:
                    log.seek(max(0, os.fstat(log.fileno()).st_size - 32000))
                    return log.read().decode("utf8", "replace")
            elif route == "detach":
                self.draft(f)
                target = self.attachment(f, p["kind"], p["name"])
                require(real(target) and target.is_file(), "未找到文件")
                dest = f / ".farm/detached" / uuid.uuid4().hex
                dest.mkdir(parents=True)
                target.rename(dest / target.name)
            else:
                raise ValueError("未知请求")

    def attachment(self, f, kind, name):
        require(kind in ("data", "references"), "无效目录")
        require(
            re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]{1,220}', name)
            and name == name.strip(" .")
            and name.split(".")[0].upper()
            not in {"NUL", "PRN", "CON", "AUX", *[f"{t}{i}" for t in ("COM", "LPT") for i in range(10)]},
            "请使用普通文件名",
        )
        require(real(f / kind), "无效路径")
        return f / kind / name

    def upload(self, key, kind, name, stage, stream, size):
        with self.lock:
            f = self.field(key)
            require(self.draft(f)["stage"]["id"] == stage, "请刷新阶段")
            dst = self.attachment(f, kind, name)
            require(not dst.exists(), "同名文件已存在，请先移除或改名")
            tmp = f / ".farm" / uuid.uuid4().hex
        try:
            with tmp.open("xb") as writer:
                while size:
                    chunk = stream.read(min(1024 * 1024, size))
                    require(chunk, "上传中断")
                    writer.write(chunk)
                    size -= len(chunk)
            with self.lock:
                require(self.draft(f)["stage"]["id"] == stage and not dst.exists(), "阶段或文件已变化")
                tmp.rename(dst)
        finally:
            tmp.unlink(missing_ok=True)


class Handler(BaseHTTPRequestHandler):
    def local(self):
        return self.headers.get("Host") in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        )

    def send(self, data, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path == "/":
            path = "/index.html"
        types = {
            "/index.html": "text/html",
            "/app.js": "text/javascript",
            "/style.css": "text/css",
            "/farm.svg": "image/svg+xml",
            "/mark.svg": "image/svg+xml",
        }
        if path not in types:
            return self.send_error(404)
        self.send((WEB / path[1:]).read_bytes(), types[path])

    def do_POST(self):
        if (
            not self.local()
            or self.headers.get("Origin") != "http://" + self.headers.get("Host", "")
            or self.headers.get("X-Idea-Farm") != "local"
        ):
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            require(size >= 0, "无效大小")
            farm = self.server.farm
            path = urlsplit(self.path).path
            if path == "/upload":
                farm.upload(
                    self.headers["X-Field"],
                    self.headers["X-Kind"],
                    unquote(self.headers["X-Name"]),
                    int(self.headers["X-Stage"]),
                    self.rfile,
                    size,
                )
                result = None
            else:
                require(size < 2_000_000, "配置过大")
                result = farm.handle(path[1:], json.loads(self.rfile.read(size)))
            reply = json.dumps({"value": result}, allow_nan=False)
        except (KeyError, TypeError, ValueError, OSError, RecursionError) as e:
            reply = json.dumps({"error": str(e) or "请求无效"})
        self.send(reply.encode())

    def log_message(self, *args):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=init.ROOT.parent / "idea-fields")
    ap.add_argument("--port", type=int, default=18765)
    ap.add_argument("--carbon", type=Path, help="Optional local archive, read-only")
    ap.add_argument("--highlight", default="")
    opts = ap.parse_args()
    archive = None
    if opts.carbon:
        from examples.carbon.archive import snapshot

        archive = snapshot(opts.carbon, opts.highlight, read)
    server = ThreadingHTTPServer(("127.0.0.1", opts.port), Handler)
    server.farm = Farm(opts.root, archive)
    print(f"Idea Farm: http://127.0.0.1:{server.server_port}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

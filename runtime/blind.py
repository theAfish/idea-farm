"""Owner-only evaluation. No field, service credentials or research process involved."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def separate(paths):
    programs = Path(os.environ.get("IDEA_FARM_AGENTS", Path.home() / ".local/share/idea-farm/agents"))
    protected = [Path("/usr"), programs.resolve()]
    if os.getenv("IDEA_FARM_ENV"):
        protected.append(Path(os.environ["IDEA_FARM_ENV"]).resolve())
    for path in paths:
        if not path.is_dir() or any((p / "task.json").exists() for p in [path, *path.parents]):
            sys.exit("Use dedicated directories outside research fields")
        if any(path == p or path in p.parents or p in path.parents for p in protected):
            sys.exit("Prediction, input, judge and runtime directories must not overlap")
        protected.append(path)


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from isolation import ro, system_box

    model, inputs, judge = (Path(v).resolve(strict=True) for v in sys.argv[1:4])
    separate([model, inputs, judge])
    seconds = int(sys.argv[4])
    base, python = system_box()

    def run(name, mounts, directory, stdin, limit):
        cmd = base + mounts + ["--chdir", directory, "--", python, "-B", name + ".py"]
        with tempfile.TemporaryFile() as output:
            try:
                code = subprocess.call(
                    cmd, env={}, stdin=stdin, stdout=output, stderr=subprocess.DEVNULL, timeout=seconds
                )
            except subprocess.TimeoutExpired:
                sys.exit(f"{name} timed out")
            output.seek(0)
            data = output.read(limit + 1)
            if code or len(data) > limit:
                sys.exit(f"{name} failed or exceeded output limit")
            return data

    mounts = ro(model, "/model") + ro(inputs, "/inputs")
    if "--gpu" in sys.argv[5:]:
        mounts += ["--dev-bind", "/dev/dxg", "/dev/dxg"]
    predictions = run("predict", mounts, "/model", subprocess.DEVNULL, 64 * 1024 * 1024)
    with tempfile.TemporaryFile() as stream:
        stream.write(predictions)
        stream.seek(0)
        result = run("score", ro(judge, "/judge"), "/judge", stream, 65536)
    try:
        metrics = json.loads(result)["metrics"]
        if (
            not isinstance(metrics, dict)
            or not metrics
            or any(type(v) not in (float, int) for v in metrics.values())
        ):
            raise ValueError
        print(json.dumps({"metrics": metrics}, allow_nan=False))
    except (TypeError, ValueError, KeyError, RecursionError):
        sys.exit("Judge must return a JSON object with finite numeric metrics")


if __name__ == "__main__":
    main()

"""Executes a candidate locally and writes one submission."""

import datetime
import json
import os
import platform
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

from .core import (
    EVIDENCE,
    BenchError,
    Repo,
    folder_digest,
    load_candidate,
    read_data,
    sha256,
    summarise,
    write_json,
    write_text,
)

LOAD_TIMEOUT_S = 1800


class Worker:
    def __init__(self, adapter: Path, function: str, setup: dict):
        self.process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("worker.py")), str(adapter), function],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=adapter.parent,
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"},
            encoding="utf-8",
        )
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            ready = self.ask(setup, LOAD_TIMEOUT_S)
            if ready is None:
                raise BenchError("The adapter did not finish loading")
            if "fatal" in ready:
                raise BenchError(f"The adapter failed to load: {ready['fatal']}")
        except BaseException:
            self.close()
            raise

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def ask(self, message: object, timeout_s: float) -> dict | None:
        """Return the reply, or None on timeout. A dead process is an error reply."""
        try:
            self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            line = self.lines.get(timeout=timeout_s)
        except queue.Empty:
            return None
        except OSError:
            line = None
        if line is None:
            return {"status": "error", "output": None, "elapsed_ms": None, "dead": True,
                    "fatal": "the process stopped"}
        return json.loads(line)

    def close(self) -> None:
        self.process.kill()
        self.process.wait()
        self.process.stdin.close()


def cpu_name() -> str:
    try:
        if sys.platform == "win32":
            import winreg

            key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
                return winreg.QueryValueEx(handle, "ProcessorNameString")[0].strip()
        if sys.platform == "darwin":
            command = ["sysctl", "-n", "machdep.cpu.brand_string"]
            return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    return platform.processor() or platform.machine()


def environment(device: str, override: Path | None) -> dict:
    detected = {
        "device": device,
        "cpu": cpu_name(),
        "ram_gib": round(psutil.virtual_memory().total / 2**30, 1),
        "os": f"{platform.system()} {platform.release()}",
        "accelerators": [],
        "runtime": {
            "engine": platform.python_implementation(),
            "version": platform.python_version(),
            "backend": "CPU",
            "threads": 1,
        },
        "settings": {},
    }
    return {**detected, **(read_data(override) if override else {})}


def run_directory(parent: Path, stem: str) -> tuple[str, Path]:
    for number in range(1, 1000):
        name = stem if number == 1 else f"{stem}-{number}"
        try:
            (parent / name).mkdir(parents=True)
            return name, parent / name
        except FileExistsError:
            continue
    raise BenchError(f"Too many runs named {stem}")


def verified_artifacts(candidate: dict, given: list[str]) -> dict:
    paths = {}
    for item in given:
        role, _, path = item.partition("=")
        paths[role] = Path(path).resolve()
    result = {}
    for artifact in candidate["artifacts"]:
        role = artifact["role"]
        if role not in paths:
            raise BenchError(
                f"Download {artifact['uri']} (revision {artifact['revision']}) and pass --artifact {role}=<file>"
            )
        if not paths[role].is_file() or sha256(paths[role]) != artifact["sha256"]:
            raise BenchError(f"{role}: the file is missing or its SHA-256 differs from candidate.yaml")
        result[role] = str(paths[role])
    return result


def predict_all(repo: Repo, suite: dict, cases: list[dict], start_worker) -> list[dict]:
    protocol = suite["protocol"]
    timeout_s = protocol["timeout_ms"] / 1000
    cold = protocol["timing_scope"] == "cold-end-to-end"
    base = repo.root / "datasets" / suite["dataset"]["id"] / suite["dataset"]["version"]
    rows, worker = [], None
    try:
        for case in cases:
            case_input = {"id": case["id"], "language": case["language"], "input_mode": case["input_mode"]}
            if "input" in case:
                case_input["input"] = case["input"]
            case_input["assets"] = [str(base / asset["path"]) for asset in case.get("assets", [])]
            for repeat in range(1, protocol["repeats"] + 1):
                start = time.perf_counter()
                worker = worker or start_worker()
                remaining = timeout_s - (time.perf_counter() - start) if cold else timeout_s
                reply = worker.ask(case_input, remaining) if remaining > 0 else None
                elapsed = (time.perf_counter() - start) * 1000
                if reply is None:
                    reply = {"status": "timeout", "output": None, "elapsed_ms": protocol["timeout_ms"]}
                elif cold and reply["status"] != "error":
                    reply["elapsed_ms"] = elapsed
                if cold or reply["status"] == "timeout" or reply.get("dead"):
                    worker.close()
                    worker = None
                keep = repeat == protocol["quality_repeat"]
                rows.append({
                    "case_id": case["id"],
                    "repeat": repeat,
                    "status": reply["status"],
                    "output": reply["output"] if keep else None,
                    "elapsed_ms": None if reply["elapsed_ms"] is None else round(reply["elapsed_ms"], 4),
                })
    finally:
        if worker:
            worker.close()
    return rows


def run(
    repo: Repo,
    reference: str,
    suite_id: str,
    device: str,
    handle: str,
    operator: str,
    artifacts: list[str],
    environment_file: Path | None = None,
    reproduces: str | None = None,
) -> Path:
    repo.require_active()
    suite_path, suite, cases = repo.suite(suite_id)
    folder, candidate = load_candidate(repo.root, reference)
    if candidate["task_contract"] != suite["task_contract"]["id"]:
        raise BenchError(f"{reference}: task_contract differs from the suite")
    adapter = candidate["adapter"]
    if adapter["kind"] == "builtin":
        source, function = repo.root / "runner" / f"{adapter['id']}.py", "predict"
    else:
        source, function = folder / "adapter.py", adapter["entrypoint"].split(":")[1]
    if not source.is_file():
        raise BenchError(f"{source}: adapter not found")
    setup = {
        "parameters": candidate["parameters"],
        "artifacts": verified_artifacts(candidate, artifacts),
        "seed": suite["protocol"]["seed"],
    }
    env = environment(device, environment_file)
    rows = predict_all(repo, suite, cases, lambda: Worker(source, function, setup))
    counts, timing = summarise(rows, suite)
    metrics = repo.score(cases, rows, suite)

    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    split = suite["dataset"]["split"]
    home = repo.root / (".local/runs" if split == "dev" else "submissions") / candidate["id"]
    name, target = run_directory(home, f"{today}_{device}_{handle}")
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    write_text(target / "predictions.jsonl", text)
    write_json(target / "result.json", {
        "schema_version": 1,
        "run": name,
        "date": today,
        "device": device,
        "handle": handle,
        "operator": operator,
        "reproduces": reproduces,
        "candidate": reference,
        "candidate_sha256": folder_digest(folder),
        "suite": suite_id,
        "suite_sha256": sha256(suite_path),
        "seed": suite["protocol"]["seed"],
        "evidence_class": EVIDENCE[split],
        "environment": env,
        "predictions_sha256": sha256(target / "predictions.jsonl"),
        "counts": counts,
        "metrics": metrics,
        "timing": timing,
    })
    return target

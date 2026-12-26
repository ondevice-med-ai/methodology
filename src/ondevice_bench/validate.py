"""Checks a contribution as data. Contributed code is never imported or executed."""

import re
import subprocess
from pathlib import Path

from .core import (
    DATE,
    EVIDENCE,
    SLUG,
    BenchError,
    Repo,
    check_schema,
    close,
    folder_digest,
    load_candidate,
    load_checked,
    parse_json,
    parse_yaml,
    read_data,
    real_date,
    sha256,
    shared_schema,
    summarise,
)

RUN = rf"{DATE}_{SLUG}_{SLUG}"
FLOWS = {
    "candidate": re.compile(rf"(candidates/{SLUG}/r[1-9][0-9]*)/(?:candidate\.yaml|adapter\.py)"),
    "submission": re.compile(rf"(submissions/{SLUG}/{RUN})/(?:result\.json|predictions\.jsonl)"),
    "study": re.compile(rf"(studies/{DATE}-{SLUG})/.+"),
    "proposal": re.compile(rf"(proposals/{DATE}-{SLUG})/.+"),
}
LOCAL_PATH = re.compile(rb"[A-Za-z]:[\\/]+Users[\\/]|/home/[a-z]|/Users/[A-Za-z]")


def git(root: Path, *arguments: str) -> list[str]:
    result = subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, encoding="utf-8")
    if result.returncode:
        raise BenchError(f"git {arguments[0]} failed: {result.stderr.strip()}")
    return [item for item in result.stdout.split("\0") if item]


def changed_files(root: Path, base: str) -> list[tuple[str, str]]:
    """Status and path of every change since the base, including files not committed yet."""
    merge_base = git(root, "merge-base", base, "HEAD")[0].strip()
    fields = git(root, "diff", "--name-status", "--no-renames", "-z", merge_base)
    changes = list(zip(fields[::2], fields[1::2], strict=True))
    return changes + [("A", path) for path in git(root, "ls-files", "--others", "--exclude-standard", "-z")]


def classify(changes: list[tuple[str, str]]) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for status, path in changes:
        if status != "A":
            raise BenchError(f"{path}: published files cannot be changed or removed")
        for flow, pattern in FLOWS.items():
            if match := pattern.fullmatch(path):
                found.setdefault(flow, set()).add(match[1])
                break
        else:
            raise BenchError(f"{path}: this path is not open to contributions. See AGENTS.md")
    if len(found) > 1 and set(found) != {"candidate", "submission"}:
        raise BenchError(f"One contribution type per pull request, found {sorted(found)}")
    return found


def check_files(root: Path, paths: list[str], limits: dict) -> None:
    total = 0
    for path in paths:
        file = root / path
        if file.is_symlink() or not file.is_file():
            raise BenchError(f"{path}: only regular files are accepted")
        size = file.stat().st_size
        total += size
        if size > limits["file_bytes"]:
            raise BenchError(f"{path}: {size} bytes, the limit is {limits['file_bytes']}")
        if LOCAL_PATH.search(file.read_bytes()):
            raise BenchError(f"{path}: contains a path from a personal computer")
    if total > limits["contribution_bytes"]:
        raise BenchError(f"The contribution is {total} bytes, the limit is {limits['contribution_bytes']}")


def read_predictions(path: Path, cases: list[dict], suite: dict, trusted: Repo) -> list[dict]:
    schema = {"$ref": "#/$defs/prediction", "$defs": shared_schema("result")["$defs"]}
    output_file = trusted.root / "schemas" / "output.schema.json"
    output_schema = read_data(output_file) if output_file.is_file() else {}
    protocol, rows = suite["protocol"], []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        where = f"{path}:{number}"
        try:
            row = parse_json(line)
        except ValueError as error:
            raise BenchError(f"{where}: {error}") from None
        check_schema(row, schema, where)
        if row["output"] is not None:
            check_schema(row["output"], output_schema, f"{where}: output")
        elif row["status"] == "ok" and row["repeat"] == protocol["quality_repeat"]:
            raise BenchError(f"{where}: an ok row needs its output in the quality repeat")
        rows.append(row)
    expected = [(case["id"], n) for case in cases for n in range(1, protocol["repeats"] + 1)]
    if [(row["case_id"], row["repeat"]) for row in rows] != expected:
        raise BenchError(f"{path}: expected {len(expected)} rows, one per case and repeat, in manifest order")
    return rows


def check_submission(root: Path, folder: Path, trusted: Repo, actor: str | None) -> dict:
    result = load_checked(folder / "result.json", "result")
    where = str(folder)
    real_date(result["date"], where)
    stem = f"{result['date']}_{result['device']}_{result['handle']}"
    if result["run"] != folder.name or not re.fullmatch(re.escape(stem) + r"(-([2-9]|[1-9][0-9]+))?", folder.name):
        raise BenchError(f"{where}: the folder name must be {stem}, plus -2, -3… if it is taken")
    if actor and actor.lower() != result["operator"].lower():
        raise BenchError(f"{where}: operator {result['operator']} is not the pull request author {actor}")
    if result["candidate"].split("/")[0] != folder.parent.name:
        raise BenchError(f"{where}: candidate and folder differ")
    suite_path, suite, cases = trusted.suite(result["suite"])
    candidate_dir, candidate = load_candidate(root, result["candidate"])
    if candidate["task_contract"] != suite["task_contract"]["id"]:
        raise BenchError(f"{where}: the candidate was made for another task contract")
    split = suite["dataset"]["split"]
    if split == "dev":
        raise BenchError(f"{where}: development runs stay local. Submit a run on a public suite")
    predictions = folder / "predictions.jsonl"
    if not predictions.is_file():
        raise BenchError(f"{predictions}: file not found")
    rows = read_predictions(predictions, cases, suite, trusted)
    counts, timing = summarise(rows, suite)
    recomputed = {
        "candidate_sha256": folder_digest(candidate_dir),
        "suite_sha256": sha256(suite_path),
        "predictions_sha256": sha256(predictions),
        "evidence_class": EVIDENCE[split],
        "seed": suite["protocol"]["seed"],
        "counts": counts,
        "timing": timing,
    }
    for field, value in recomputed.items():
        if result[field] != value:
            raise BenchError(f"{where}: {field} is {result[field]}, recomputed {value}")
    metrics = trusted.score(cases, rows, suite)
    if set(metrics) != set(result["metrics"]):
        raise BenchError(f"{where}: metrics must be {sorted(metrics)}")
    for name, value in metrics.items():
        if not close(result["metrics"][name], value):
            raise BenchError(f"{where}: {name} is {result['metrics'][name]}, recomputed {value}")
    if result["reproduces"]:
        original = load_checked(trusted.root / "submissions" / result["reproduces"] / "result.json", "result")
        for field in ("candidate", "candidate_sha256", "suite", "suite_sha256", "seed"):
            if original[field] != result[field]:
                raise BenchError(f"{where}: {field} differs from the run it reproduces")
    return result


def check_study(folder: Path) -> None:
    file = folder / "README.md"
    if not file.is_file():
        raise BenchError(f"{file}: file not found")
    match = re.match(r"---\n(.*?)\n---\n", file.read_text(encoding="utf-8"), re.DOTALL)
    if not match:
        raise BenchError(f"{file}: the header between --- lines is missing")
    header = parse_yaml(match[1], str(file))
    check_schema(header, shared_schema("study-header"), str(file))
    real_date(header["date"], str(file))


def check_proposal(folder: Path, trusted: Repo) -> None:
    file = folder / "case.json"
    data = load_checked(file, "proposal")
    dataset, version = data["dataset"].split("/")
    published = (trusted.root / "datasets" / dataset / version / "manifest.json").is_file()
    if data["kind"] == "correction":
        if not published:
            raise BenchError(f"{file}: a correction needs a published dataset version")
        _, manifest = trusted.manifest(dataset, version)
        if data["correction"]["case_id"] not in {case["id"] for case in manifest["cases"]}:
            raise BenchError(f"{file}: unknown case {data['correction']['case_id']}")
        return
    if not published and data["dataset"] not in trusted.config["planned_datasets"]:
        raise BenchError(f"{file}: {data['dataset']} is neither published nor planned in bench.yaml")
    for asset in data["case"].get("assets", []):
        path = folder / asset["path"]
        if not path.is_file() or sha256(path) != asset["sha256"]:
            raise BenchError(f"{file}: {asset['path']} is missing or its digest differs")


def check_repository(repo: Repo) -> int:
    """Check the maintainer's side: configuration, datasets and suites."""
    checked = 0
    for name in ("README.md", "AGENTS.md", "TASK.md"):
        if not (repo.root / name).is_file():
            raise BenchError(f"{name} is missing")
    for name in repo.config.get("legacy_datasets", []):
        if not (repo.root / "datasets" / name).is_dir():
            raise BenchError(f"bench.yaml: legacy dataset {name} not found")
    for path in sorted(repo.root.glob("datasets/*/v*/manifest.json")):
        dataset, version = path.parent.parent.name, path.parent.name
        if not repo.is_legacy(dataset, version):
            repo.manifest(dataset, version)
            checked += 1
    for path in sorted(repo.root.glob("suites/*.json")):
        repo.suite(path.stem)
        checked += 1
    return checked


def validate_changes(root: Path, trusted: Repo, base: str, actor: str | None) -> list[str]:
    changes = changed_files(root, base)
    if not changes:
        return ["No changes"]
    try:
        found = classify(changes)
    except BenchError:
        if not (actor and trusted.is_maintainer(actor)):
            raise
        check_repository(Repo(root))
        return ["Maintainer change to the infrastructure: repository structure checked"]
    check_files(root, [path for _, path in changes], trusted.config["limits"])
    if {"candidate", "submission"} & set(found):
        trusted.require_active()
    used = set()
    for path in sorted(found.get("submission", ())):
        used.add("candidates/" + check_submission(root, root / path, trusted, actor)["candidate"])
    for path in sorted(found.get("candidate", ())):
        load_candidate(root, path.removeprefix("candidates/"))
        if path not in used:
            raise BenchError(f"{path}: add at least one run of this revision on a public suite")
    for path in sorted(found.get("study", ())):
        check_study(root / path)
    for path in sorted(found.get("proposal", ())):
        check_proposal(root / path, trusted)
    return [f"OK {path}" for paths in found.values() for path in sorted(paths)]

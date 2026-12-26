import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from ondevice_bench.core import BenchError, Repo, folder_digest, shared_schema
from ondevice_bench.leaderboard import build, markdown
from ondevice_bench.runner import run
from ondevice_bench.validate import classify, validate_changes

EXAMPLE = Path(__file__).parents[1] / "example"
ADAPTER = "candidates/alias-table/r1/adapter.py"


def git(root, *args):
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "core.autocrlf=false"]
    subprocess.run(["git", "-C", str(root), *identity, *args], check=True, capture_output=True)


@pytest.fixture
def base(tmp_path):
    root = tmp_path / "head"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns(".local", "submissions", "__pycache__"))
    (root / ".gitignore").write_text(".local/\n__pycache__/\n")
    git(root, "init", "-b", "main")
    git(root, "add", ".")
    git(root, "commit", "-m", "base")
    shutil.copytree(root, tmp_path / "trusted")
    return root


def submit(root, operator="example-user", reproduces=None, suite="toy-public-v1", candidate="alias-table/r1"):
    return run(Repo(root), candidate, suite, "toy-cpu", operator.lower(), operator, [], None, reproduces)


def check(root, actor="example-user"):
    return validate_changes(root, Repo(root.parent / "trusted"), "main", actor)


def edit(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def bench(root, *args):
    return subprocess.run([sys.executable, "-m", "ondevice_bench.cli", "--root", str(root), *args],
                          capture_output=True, encoding="utf-8")


def test_run_validates_and_scores_abstention(base):
    result = json.loads((submit(base) / "result.json").read_text(encoding="utf-8"))
    assert result["counts"] == {"total": 4, "ok": 2, "abstained": 2, "failed": 0}
    assert result["metrics"] == {"accuracy": 0.75, "wrong-answers": 0}
    assert result["timing"]["samples"] == 12
    assert check(base)[0].startswith("OK submissions/alias-table/")


def test_same_day_runs_get_a_suffix(base):
    first, second = submit(base), submit(base)
    assert second.name == first.name + "-2"
    assert len(check(base)) == 2


def test_dev_runs_stay_local(base):
    assert ".local" in submit(base, suite="toy-dev-v1").parts
    assert check(base) == ["No changes"]


@pytest.mark.parametrize("change, message", [
    (lambda d: d["metrics"].update(accuracy=1.0), "accuracy"),
    (lambda d: d["counts"].update(total=5), "counts"),
    (lambda d: d["timing"].update(median=0.0), "timing"),
    (lambda d: d.update(evidence_class="blind"), "evidence_class"),
    (lambda d: d.update(operator="someone-else"), "pull request author"),
    (lambda d: d.update(candidate_sha256="0" * 64), "candidate_sha256"),
])
def test_altered_results_are_rejected(base, change, message):
    edit(submit(base) / "result.json", change)
    with pytest.raises(BenchError, match=message):
        check(base)


def test_missing_prediction_is_rejected(base):
    path = submit(base) / "predictions.jsonl"
    path.write_text("".join(path.read_text().splitlines(True)[:-1]))
    with pytest.raises(BenchError, match="expected 12 rows"):
        check(base)


@pytest.mark.parametrize("path", [
    ".github/workflows/ci.yml", "scorer/score.py", "suites/toy-public-v1.json", "bench.yaml", "leaderboard.md",
])
def test_infrastructure_is_closed_to_contributors(base, path):
    (base / path).parent.mkdir(parents=True, exist_ok=True)
    (base / path).write_text("changed")
    with pytest.raises(BenchError, match="published files|not open"):
        check(base)


def test_published_files_are_frozen():
    with pytest.raises(BenchError, match="cannot be changed"):
        classify([("M", "candidates/alias-table/r1/adapter.py")])


def test_validation_uses_the_trusted_scorer_and_never_runs_adapters(base):
    marker = base.parent / "executed"
    folder = base / "candidates/new-one/r1"
    shutil.copytree(base / "candidates/alias-table/r1", folder)
    text = (folder / "candidate.yaml").read_text().replace("id: alias-table", "id: new-one")
    (folder / "candidate.yaml").write_text(text, newline="\n")
    submission = submit(base, candidate="new-one/r1")
    with (folder / "adapter.py").open("a", newline="\n") as file:
        file.write(f"\nopen({str(marker.as_posix())!r}, 'w').close()\n")
    edit(submission / "result.json", lambda d: d.update(candidate_sha256=folder_digest(folder)))
    try:
        check(base)
    except BenchError as error:
        assert "personal computer" in str(error)
    assert not marker.exists()


def test_candidate_needs_a_run(base):
    shutil.copytree(base / "candidates/alias-table/r1", base / "candidates/alias-table/r2")
    path = base / "candidates/alias-table/r2/candidate.yaml"
    path.write_text(path.read_text().replace("revision: 1", "revision: 2"), newline="\n")
    with pytest.raises(BenchError, match="at least one run"):
        check(base)


def test_timeouts_and_errors_stay_in_the_total(base):
    (base / ADAPTER).write_text(
        "import sys, time\n"
        "def predict(case, state):\n"
        "    label = case['input']['label']\n"
        "    print('noise')\n"
        "    if label == 'Flu':\n        time.sleep(9)\n"
        "    if label == 'Flumina':\n        raise ValueError('x')\n"
        "    if label == 'Mista':\n        sys.exit(1)\n"
        "    return {'concept': 'toy-a'}\n"
    )
    result = json.loads((submit(base) / "result.json").read_text(encoding="utf-8"))
    assert result["counts"] == {"total": 4, "ok": 1, "abstained": 0, "failed": 3}
    assert result["timing"]["samples"] == 3


def test_frozen_suite_detects_changes(base):
    with (base / "scorer/score.py").open("a") as file:
        file.write("# changed\n")
    with pytest.raises(BenchError, match="scorer changed"):
        submit(base)


def test_leaderboard_labels(base):
    original = submit(base)
    reference = f"alias-table/{original.name}"

    def label():
        return next(r for r in build(Repo(base))["suites"][0]["runs"] if r["run"] == reference)["label"]

    assert label() == "self-reported"
    submit(base, reproduces=reference)
    assert label() == "self-reported"
    submit(base, "Other-User", reference)
    assert label() == "reproduced"
    submit(base, "Example-Maintainer", reference)
    assert label() == "maintainer-verified"
    board = build(Repo(base))
    assert markdown(board) == markdown(build(Repo(base)))
    assert "maintainer-verified" in markdown(board)


def test_design_stage(base):
    path = base / "bench.yaml"
    path.write_text(path.read_text().replace("stage: active", "stage: design"))
    refused = bench(base, "run", "alias-table/r1", "--suite", "toy-public-v1", "--device", "d", "--handle", "h")
    assert refused.returncode and "design stage" in refused.stderr
    git(base, "checkout", "bench.yaml")
    assert bench(base, "new-study", "first-look").returncode == 0
    assert check(base)[0].startswith("OK studies/")


def test_legacy_datasets_are_left_alone(base):
    old = base / "datasets" / "older" / "v1"
    old.mkdir(parents=True)
    (old / "manifest.json").write_text('{"documents": []}', encoding="utf-8")
    assert bench(base, "validate").returncode != 0
    config = base / "bench.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "legacy_datasets: [older/v1]\n", encoding="utf-8")
    assert bench(base, "validate").returncode == 0
    refused = bench(base, "new-case", "wrong-unit", "--fix", "older/v1/case-1")
    assert refused.returncode != 0 and "before the shared format" in refused.stderr
    shutil.rmtree(old)
    assert "older/v1 not found" in bench(base, "validate").stderr


def test_case_proposals(base):
    assert bench(base, "new-case", "odd-label", "--dataset", "toy-aliases/v2").returncode == 0
    assert check(base)[0].startswith("OK proposals/")
    assert bench(base, "new-case", "wrong", "--fix", "toy-aliases/v1/none").returncode
    assert bench(base, "new-case", "other", "--dataset", "unknown/v1").returncode == 0
    with pytest.raises(BenchError, match="neither published nor planned"):
        check(base)


def test_new_candidate_and_revision(base):
    assert bench(base, "new-candidate", "mine").returncode == 0
    assert bench(base, "new-candidate", "mine", "--revise").stdout.strip() == "candidates/mine/r2"
    assert submit(base, candidate="mine/r2").is_dir()


@pytest.mark.parametrize("name", [
    "bench", "candidate", "manifest", "proposal", "result", "study-header", "suite",
])
def test_schemas_are_valid(name):
    from jsonschema import Draft202012Validator

    Draft202012Validator.check_schema(shared_schema(name))

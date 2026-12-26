"""Files, digests, schemas and scoring shared by every command."""

import datetime
import hashlib
import importlib.util
import json
import re
import statistics
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker

SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
EVIDENCE = {"dev": "dev", "public": "retrospective"}


class BenchError(Exception):
    """A problem the contributor can fix. The message says where it is."""


def package_dir(name: str) -> Path:
    installed = Path(__file__).parent / name
    return installed if installed.is_dir() else Path(__file__).parents[2] / name


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def folder_digest(folder: Path) -> str:
    """SHA-256 of `<file sha256>  <relative path>` lines, sorted by path."""
    if not folder.is_dir():
        raise BenchError(f"{folder}: folder not found")
    files = {
        path.relative_to(folder).as_posix(): path
        for path in folder.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }
    lines = "".join(f"{sha256(files[name])}  {name}\n" for name in sorted(files))
    return hashlib.sha256(lines.encode()).hexdigest()


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, data: object) -> None:
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


class _Loader(yaml.SafeLoader):
    """Safe YAML that rejects duplicate keys and keeps dates as text."""


def _mapping(loader: _Loader, node: yaml.MappingNode) -> dict:
    keys = [loader.construct_object(key) for key, _ in node.value]
    if len(keys) != len(set(keys)):
        raise yaml.YAMLError(f"duplicate key at line {node.start_mark.line + 1}")
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)
_Loader.add_constructor("tag:yaml.org,2002:timestamp", lambda loader, node: node.value)


def _unique(pairs: list) -> dict:
    if len(pairs) != len({key for key, _ in pairs}):
        raise ValueError("duplicate key")
    return dict(pairs)


def _reject_constant(value: str) -> None:
    raise ValueError(f"{value} is not valid JSON")


def parse_json(text: str) -> object:
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_reject_constant)


def parse_yaml(text: str, where: str) -> object:
    try:
        return yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as error:
        raise BenchError(f"{where}: {error}") from None


def read_data(path: Path) -> object:
    try:
        text = path.read_text(encoding="utf-8")
        return parse_yaml(text, str(path)) if path.suffix in (".yaml", ".yml") else parse_json(text)
    except FileNotFoundError:
        raise BenchError(f"{path}: file not found") from None
    except ValueError as error:
        raise BenchError(f"{path}: {error}") from None


def check_schema(data: object, schema: dict, where: str) -> None:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    error = next(iter(sorted(validator.iter_errors(data), key=lambda e: list(map(str, e.path)))), None)
    if error:
        field = "/".join(map(str, error.absolute_path)) or "top level"
        raise BenchError(f"{where}: {field}: {error.message[:300]}")


def shared_schema(name: str) -> dict:
    return json.loads((package_dir("schemas") / f"{name}.schema.json").read_text(encoding="utf-8"))


def load_checked(path: Path, schema: str) -> dict:
    data = read_data(path)
    check_schema(data, shared_schema(schema), str(path))
    return data


def real_date(text: str, where: str) -> None:
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        raise BenchError(f"{where}: {text} is not a calendar date") from None


def close(a: float | None, b: float | None, tolerance: float = 1e-9) -> bool:
    return a is b if a is None or b is None else abs(a - b) <= tolerance + 1e-12


class Repo:
    """A benchmark repository. Its scorer runs, so point it at a trusted checkout."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.config = load_checked(self.root / "bench.yaml", "bench")

    def require_active(self) -> None:
        if self.config["stage"] != "active":
            raise BenchError(
                "This benchmark is in its design stage, so it does not accept candidates or runs yet. "
                "You can contribute a study (bench new-study) or a case (bench new-case)."
            )

    def is_maintainer(self, login: str) -> bool:
        return login.lower() in {name.lower() for name in self.config["maintainers"]}

    def is_legacy(self, dataset: str, version: str) -> bool:
        return f"{dataset}/{version}" in self.config.get("legacy_datasets", [])

    def manifest(self, dataset: str, version: str) -> tuple[Path, dict]:
        path = self.root / "datasets" / dataset / version / "manifest.json"
        if self.is_legacy(dataset, version):
            raise BenchError(
                f"{dataset}/{version} was published before the shared format, so suites and correction files "
                "cannot use it. Open an issue to report a mistake in it."
            )
        data = load_checked(path, "manifest")
        if (data["id"], data["version"]) != (dataset, version):
            raise BenchError(f"{path}: id and version do not match the folder")
        ids, groups = set(), {}
        for case in data["cases"]:
            if case["id"] in ids:
                raise BenchError(f"{path}: duplicate case {case['id']}")
            ids.add(case["id"])
            if groups.setdefault(case["group"], case["split"]) != case["split"]:
                raise BenchError(f"{path}: group {case['group']} appears in two splits")
            for asset in case.get("assets", []):
                file = path.parent / asset["path"]
                if not file.is_file() or sha256(file) != asset["sha256"]:
                    raise BenchError(f"{path}: {case['id']}: {asset['path']} is missing or its digest differs")
        return path, data

    def suite_digests(self, suite: dict) -> dict:
        path, _ = self.manifest(suite["dataset"]["id"], suite["dataset"]["version"])
        return {
            "task_contract": folder_digest(self.root / "schemas"),
            "dataset": sha256(path),
            "scorer": folder_digest(self.root / "scorer"),
        }

    def suite(self, suite_id: str) -> tuple[Path, dict, list[dict]]:
        """Return a frozen suite and its selected cases, in manifest order."""
        path = self.root / "suites" / f"{suite_id}.json"
        suite = load_checked(path, "suite")
        if suite["id"] != suite_id:
            raise BenchError(f"{path}: id does not match the file name")
        digests = self.suite_digests(suite)
        recorded = {
            "task_contract": suite["task_contract"]["sha256"],
            "dataset": suite["dataset"]["manifest_sha256"],
            "scorer": suite["scorer"]["sha256"],
        }
        for name, digest in digests.items():
            if recorded[name] != digest:
                raise BenchError(f"{path}: {name} changed after the suite was frozen. Create a new suite ID.")
        protocol = suite["protocol"]
        if protocol["quality_repeat"] > protocol["repeats"]:
            raise BenchError(f"{path}: quality_repeat is greater than repeats")
        if suite["dataset"]["split"] not in EVIDENCE:
            raise BenchError(f"{path}: private holdout suites run only in maintainer evaluations")
        return path, suite, self.select(suite, path)

    def select(self, suite: dict, path: Path) -> list[dict]:
        wanted = suite["selectors"]
        _, manifest = self.manifest(suite["dataset"]["id"], suite["dataset"]["version"])
        cases = [
            case
            for case in manifest["cases"]
            if case["split"] == suite["dataset"]["split"]
            and (not wanted["languages"] or case["language"] in wanted["languages"])
            and (not wanted["input_modes"] or case["input_mode"] in wanted["input_modes"])
            and (not wanted["subsets"] or set(case["subsets"]) & set(wanted["subsets"]))
        ]
        if not cases:
            raise BenchError(f"{path}: the selectors match no case")
        missing = set(suite["protocol"]["controls"]) - {case["control"] for case in cases}
        if missing:
            raise BenchError(f"{path}: no selected case for controls {sorted(missing)}")
        return cases

    def score(self, cases: list[dict], predictions: list[dict], suite: dict) -> dict:
        """Score the quality repeat with this repository's own scorer."""
        source = self.root / "scorer" / "score.py"
        spec = importlib.util.spec_from_file_location("benchmark_scorer", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        quality = [row for row in predictions if row["repeat"] == suite["protocol"]["quality_repeat"]]
        metrics = module.score([{"case": c, "prediction": p} for c, p in zip(cases, quality, strict=True)])
        if set(metrics) != set(suite["metrics"]):
            raise BenchError(f"{source}: returned {sorted(metrics)}, the suite defines {sorted(suite['metrics'])}")
        return metrics


def summarise(predictions: list[dict], suite: dict) -> tuple[dict, dict]:
    """Counts from the quality repeat, timing from every completed prediction."""
    protocol = suite["protocol"]
    quality = [row["status"] for row in predictions if row["repeat"] == protocol["quality_repeat"]]
    counts = {
        "total": len(quality),
        "ok": quality.count("ok"),
        "abstained": quality.count("abstain"),
        "failed": quality.count("timeout") + quality.count("error"),
    }
    divisor = 1000 if protocol["timing_unit"] == "s/case" else 1
    times = sorted(
        row["elapsed_ms"] / divisor
        for row in predictions
        if row["status"] in ("ok", "abstain") and row["elapsed_ms"] is not None
    )
    nearest_rank = -(-95 * len(times) // 100) - 1
    timing = {
        "scope": protocol["timing_scope"],
        "unit": protocol["timing_unit"],
        "repeats": protocol["repeats"],
        "samples": len(times),
        "median": round(statistics.median(times), 4) if times else None,
        "p95": round(times[nearest_rank], 4) if times else None,
    }
    return counts, timing


def candidate_folder(root: Path, reference: str) -> Path:
    if not re.fullmatch(rf"{SLUG}/r[1-9][0-9]*", reference):
        raise BenchError(f"{reference}: expected <name>/r<N>")
    return root / "candidates" / reference


def load_candidate(root: Path, reference: str) -> tuple[Path, dict]:
    folder = candidate_folder(root, reference)
    data = load_checked(folder / "candidate.yaml", "candidate")
    if f"{data['id']}/r{data['revision']}" != reference:
        raise BenchError(f"{folder}: id and revision do not match the folder")
    if data["adapter"]["kind"] == "custom" and not (folder / "adapter.py").is_file():
        raise BenchError(f"{folder}: adapter.py is missing")
    return folder, data

"""Command line for OnDevice Med AI benchmark repositories."""

import argparse
import datetime
import re
import shutil
import sys
from pathlib import Path

from .core import (
    SLUG,
    BenchError,
    Repo,
    load_candidate,
    load_checked,
    package_dir,
    read_data,
    write_json,
    write_text,
)

CANDIDATE = """schema_version: 1
id: {name}
name: Replace with a readable name
revision: 1
author: replace-with-github-login
license: Apache-2.0
task_contract: {contract}
input_mode: text
adapter:
  kind: custom
  entrypoint: adapter.py:predict
parameters: {{}}
artifacts: []
"""
ADAPTER = '''"""Adapter for {name}."""


def load(parameters, artifacts, seed):
    """Prepare the candidate once. `artifacts` maps each role to a verified local file."""
    return parameters


def predict(case, state):
    """Return the task output, or None to abstain. See TASK.md for both formats."""
    return None
'''


def today() -> str:
    return datetime.datetime.now(datetime.UTC).date().isoformat()


def slug(value: str) -> str:
    if not re.fullmatch(SLUG, value):
        raise argparse.ArgumentTypeError(f"{value}: use lowercase letters, digits and single hyphens")
    return value


def new_folder(path: Path) -> Path:
    if path.exists():
        raise BenchError(f"{path} already exists")
    path.mkdir(parents=True)
    return path


def new_candidate(repo: Repo, args: argparse.Namespace) -> None:
    repo.require_active()
    home = repo.root / "candidates" / args.name
    revisions = sorted(int(path.name[1:]) for path in home.glob("r*") if path.name[1:].isdigit())
    if args.revise:
        if not revisions:
            raise BenchError(f"{args.name} does not exist yet. Run without --revise")
        source, _ = load_candidate(repo.root, f"{args.name}/r{revisions[-1]}")
        target = new_folder(home / f"r{revisions[-1] + 1}")
        for file in source.iterdir():
            if file.is_file():
                shutil.copyfile(file, target / file.name)
        text = (target / "candidate.yaml").read_text(encoding="utf-8")
        text = re.sub(r"(?m)^revision: \d+$", f"revision: {revisions[-1] + 1}", text)
        write_text(target / "candidate.yaml", text)
    else:
        if revisions:
            raise BenchError(f"{args.name} exists. Use --revise for a new revision")
        target = new_folder(home / "r1")
        values = {"name": args.name, "contract": repo.config["task_contract"]}
        write_text(target / "candidate.yaml", CANDIDATE.format(**values))
        write_text(target / "adapter.py", ADAPTER.format(**values))
    print(target.relative_to(repo.root).as_posix())


def new_study(repo: Repo, args: argparse.Namespace) -> None:
    target = new_folder(repo.root / "studies" / f"{today()}-{args.slug}")
    text = (package_dir("templates") / "study-README.md").read_text(encoding="utf-8")
    write_text(target / "README.md", text.replace("YYYY-MM-DD", today()))
    print((target / "README.md").relative_to(repo.root).as_posix())


def new_case(repo: Repo, args: argparse.Namespace) -> None:
    data = {
        "schema_version": 1,
        "kind": "correction" if args.fix else "new-case",
        "author": "replace-with-github-login",
        "dataset": args.dataset or "/".join(args.fix.split("/")[:2]),
        "license": "CC-BY-4.0",
        "synthetic_origin": "Explain how the synthetic case was made",
        "rationale": "Explain why it is useful",
    }
    if args.fix:
        parts = args.fix.split("/")
        if len(parts) != 3:
            raise BenchError("--fix expects <dataset>/v<N>/<case-id>")
        _, manifest = repo.manifest(parts[0], parts[1])
        if parts[2] not in {case["id"] for case in manifest["cases"]}:
            raise BenchError(f"Unknown case {parts[2]}")
        data["correction"] = {"case_id": parts[2], "field": "/reference/output", "old_value": None, "new_value": None}
    else:
        reference = {"status": "abstain"}
        data["case"] = {"group": args.slug, "input": "Replace with the input", "reference": reference}
    target = new_folder(repo.root / "proposals" / f"{today()}-{args.slug}")
    write_json(target / "case.json", data)
    print((target / "case.json").relative_to(repo.root).as_posix())


def run_command(repo: Repo, args: argparse.Namespace) -> None:
    from .runner import run

    reproduces = None
    if args.command == "reproduce":
        reproduces = args.run
        original = load_checked(repo.root / "submissions" / args.run / "result.json", "result")
        candidate, suite = original["candidate"], original["suite"]
    else:
        candidate, suite = args.candidate, args.suite
    target = run(
        repo, candidate, suite, args.device, args.handle, args.operator or args.handle,
        args.artifact, args.environment, reproduces,
    )
    print(target.relative_to(repo.root).as_posix())
    for name, value in read_data(target / "result.json")["metrics"].items():
        print(f"  {name}: {value}")


def freeze_suite(repo: Repo, args: argparse.Namespace) -> None:
    path = repo.root / "suites" / f"{args.id}.json"
    for result in repo.root.glob("submissions/*/*/result.json"):
        if read_data(result)["suite"] == args.id:
            raise BenchError(f"{args.id} already has published runs. Create a new suite ID")
    suite = read_data(path)
    digests = repo.suite_digests(suite)
    suite["methodology_tag"] = repo.config["methodology"]
    suite["task_contract"] = {"id": repo.config["task_contract"], "sha256": digests["task_contract"]}
    suite["dataset"]["manifest_sha256"] = digests["dataset"]
    suite["scorer"] = {"sha256": digests["scorer"]}
    write_json(path, suite)
    _, _, cases = repo.suite(args.id)
    print(f"{path.relative_to(repo.root).as_posix()}: {len(cases)} cases")


def validate(repo: Repo, args: argparse.Namespace) -> None:
    from .validate import check_repository, validate_changes

    if args.changed:
        trusted = Repo(args.trusted) if args.trusted else repo
        print("\n".join(validate_changes(repo.root, trusted, args.base, args.actor)))
    else:
        print(f"Repository structure is valid, {check_repository(repo)} datasets and suites checked")


def leaderboard(repo: Repo, args: argparse.Namespace) -> None:
    from .leaderboard import build, markdown, write

    if args.preview:
        print(markdown(build(repo)), end="")
    else:
        write(repo, repo.root)
        print("leaderboard.json\nleaderboard.md")


def parser() -> argparse.ArgumentParser:
    main_parser = argparse.ArgumentParser(prog="bench", description=__doc__)
    main_parser.add_argument("--root", type=Path, default=Path(), help="benchmark repository, default: here")
    commands = main_parser.add_subparsers(dest="command", required=True)

    def add(name: str, function, text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text)
        command.set_defaults(function=function)
        return command

    command = add("new-candidate", new_candidate, "create a candidate or its next revision")
    command.add_argument("name", type=slug)
    command.add_argument("--revise", action="store_true")
    command = add("run", run_command, "run a candidate on this device")
    command.add_argument("candidate", help="<name>/r<N>")
    command.add_argument("--suite", required=True, type=slug)
    reproduce = add("reproduce", run_command, "rerun a published run")
    reproduce.add_argument("run", help="<name>/<run>")
    for item in (command, reproduce):
        item.add_argument("--device", required=True, type=slug, help="short device name, such as pixel-9")
        item.add_argument("--handle", required=True, type=slug, help="your name in the run folder")
        item.add_argument("--operator", help="GitHub login, if different from the handle")
        item.add_argument("--artifact", action="append", default=[], metavar="ROLE=FILE")
        item.add_argument("--environment", type=Path, help="JSON file with accelerator, runtime and settings")
    command = add("new-study", new_study, "create a study")
    command.add_argument("slug", type=slug)
    command = add("new-case", new_case, "propose a synthetic case or a correction")
    command.add_argument("slug", type=slug)
    target = command.add_mutually_exclusive_group(required=True)
    target.add_argument("--dataset", help="<dataset>/v<N>")
    target.add_argument("--fix", help="<dataset>/v<N>/<case-id>")
    command = add("freeze-suite", freeze_suite, "maintainers: record the digests of a new suite")
    command.add_argument("id", type=slug)
    command = add("validate", validate, "check the repository or a contribution")
    command.add_argument("--changed", action="store_true", help="check the changes since --base")
    command.add_argument("--base", default="origin/main")
    command.add_argument("--trusted", type=Path, help="checkout that provides rules, suites and scorer")
    command.add_argument("--actor", help="GitHub login of the pull request author")
    command = add("leaderboard", leaderboard, "rebuild the leaderboard")
    command.add_argument("--preview", action="store_true")
    return main_parser


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    args = parser().parse_args()
    try:
        args.function(Repo(args.root), args)
    except BenchError as error:
        sys.exit(f"bench: {error}")


if __name__ == "__main__":
    main()

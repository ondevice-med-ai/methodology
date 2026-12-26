# Benchmark standard

Every `bench-*` repository has the same layout and the same `bench` command. The [example](example/) is a tiny complete benchmark you can run.

## Repository layout

| Path | Content | Needed from |
| --- | --- | --- |
| `README.md`, `AGENTS.md`, `TASK.md` | Purpose, agent instructions, task contract | Design |
| `bench.yaml` | Stage, pinned methodology release, maintainers, planned datasets, size limits | Design |
| `studies/<date>-<slug>/README.md` | Free-form research | First study |
| `proposals/<date>-<slug>/case.json` | Proposed cases and corrections | First proposal |
| `datasets/<name>/v<N>/` | Dataset card, `manifest.json` and its files | Active |
| `schemas/output.schema.json` | Format of a successful output | Active |
| `scorer/score.py` | The scorer | Active |
| `suites/<id>.json` | Frozen definitions of what is measured | Active |
| `candidates/<name>/r<N>/` | `candidate.yaml` and optional `adapter.py` | Active |
| `runner/<id>.py` | Adapters shared by several candidates | When needed |
| `submissions/<name>/<run>/` | `result.json` and `predictions.jsonl` | Active |
| `leaderboard.json`, `leaderboard.md` | Generated results | Active |
| `evaluations/<date>-<slug>/` | Reference comparisons for [adoption](RULES.md#adoption) | First comparison |

A **design-stage** repository accepts studies and case proposals. Its `TASK.md` gives the initial input and output, a worked synthetic example, the correctness criteria, the dataset plan and the open questions. A repository becomes **active** when it has a dataset, a scorer, a public suite and a baseline that runs.

Open a new repository when the task contract changes. Use suites or subsets for difficulty, language and input format within one contract.

## Names

| Item | Form |
| --- | --- |
| Names, suite IDs, devices, handles, slugs | Lowercase letters, digits and single hyphens |
| Candidate revision, dataset version | `r1`, `v1` and so on |
| Study or proposal folder | `YYYY-MM-DD-<slug>` |
| Run folder | `YYYY-MM-DD_<device>_<handle>`, with `-2`, `-3` if the name is taken |

Dates are in UTC. Refer to a run as `<candidate name>/<run>`. `operator` is a GitHub login and must match the author of the pull request.

## Contribution flows

Run commands from the root of the benchmark repository. Each command prints the paths it creates.

| Goal | Command |
| --- | --- |
| Create a candidate | `bench new-candidate <name>` |
| Change a published candidate | `bench new-candidate <name> --revise` |
| Run a candidate, on any device | `bench run <name>/r<N> --suite <suite> --device <device> --handle <handle>` |
| Reproduce a published run | `bench reproduce <name>/<run> --device <device> --handle <handle>` |
| Start a study | `bench new-study <slug>` |
| Propose a case | `bench new-case <slug> --dataset <name>/v<N>` |
| Propose a correction | `bench new-case <slug> --fix <name>/v<N>/<case-id>` |
| Check a contribution | `bench validate --changed` |

Runs on a development suite stay in `.local/`, which Git ignores. If a candidate needs weights, `bench run` names the file to download and checks its digest when you pass `--artifact <role>=<file>`. Describe accelerators, runtime and settings in a JSON file and pass it with `--environment`.

You can also report a dataset problem with the [feedback form](templates/ISSUE_TEMPLATE/dataset-feedback.yml).

## Candidates

`adapter.py` defines the function named in `candidate.yaml`:

- `predict(case, state)` returns the output described in `TASK.md`, or `None` to abstain. `case` has `id`, `language`, `input_mode`, `assets` (local file paths) and, for text or structured tasks, `input`. It never contains the reference.
- `load(parameters, artifacts, seed)` is optional. It runs once, outside the measured time of warm suites, and returns `state`. Without it, `state` is the candidate's `parameters`.

The runner starts the adapter in a separate process and stops it when a case exceeds the time limit. The process is not a security sandbox: read an adapter before you run it.

A merged revision never changes. A new prompt, weight, precision, parameter or line of code is a new revision.

## Datasets and suites

`manifest.json` lists every case with its split, group, language, input mode, subsets, control name, input and reference. Its order is the order of the predictions. The reference is either an expected output or an expected abstention. See [the splits](RULES.md#dataset-splits).

A dataset version published before its repository adopted this standard keeps its own format. List it under `legacy_datasets` in `bench.yaml`: `bench` then leaves it alone, and suites cannot use it. Keep its results where they were published. New dataset versions follow the shared format.

A suite selects cases and fixes the seed, repeats, time limit, metrics and tolerances. An empty selector means everything, values in one list are alternatives, and different lists are combined. A suite records the digests of the manifest, the scorer and `schemas/`. If one of them changes, create a new suite ID and run `bench freeze-suite <id>`.

A folder digest is the SHA-256 of one line per file, `<file SHA-256>  <relative path>`, sorted by path. Text files use LF.

`scorer/score.py` defines `score(rows)`. It receives the cases with their references and the predictions of the quality repeat, and returns the metrics named in the suite.

## Results

`predictions.jsonl` has one row per case and repeat. Its status is `ok`, `abstain`, `timeout` or `error`.

- **Quality** uses one repeat, fixed by the suite. Timeouts and errors count as failed and stay in the total.
- **Time** uses every `ok` and `abstain` row that has a measured time. The result reports the median and the 95th percentile, by nearest rank. Warm suites measure `predict`; cold suites also include starting the process and loading.

Validation treats a contribution as data and never runs its code. It uses the suites, scorer and rules of the main branch to check paths, formats, sizes and digests, then recomputes the counts, metrics and times. It cannot prove which hardware was used or whether other attempts were left out.

## Leaderboard

`bench leaderboard` builds `leaderboard.json` and a readable `leaderboard.md` from the published runs. Nobody edits them by hand.

| Label | Meaning |
| --- | --- |
| `self-reported` | The scores match the submitted predictions. Nobody else has rerun the candidate. |
| `reproduced` | Another person reran it, and every metric agreed within the suite tolerance. |
| `maintainer-verified` | As above, and that person is a maintainer listed in `bench.yaml`. |

A rerun by the same person does not change the label. Reruns that disagree stay visible. Reference comparisons and blind results are published in `evaluations/`.

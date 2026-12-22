# Agent instructions

In the target repository, read `TASK.md`, `AGENTS.md` and `bench.yaml` before editing. `bench.yaml` gives the stage: a design-stage repository accepts only studies and case proposals.

Create contributions with the [`bench` commands](BENCHMARK_STANDARD.md#contribution-flows). If a command is missing or refuses, report it instead of building the files by hand.

| Contribution | Paths you may add |
| --- | --- |
| New candidate or revision | `candidates/<name>/r<N>/` and at least one run in `submissions/<name>/<run>/` |
| Run on new hardware, or reproduction | `submissions/<name>/<run>/` |
| Study | `studies/<date>-<slug>/` |
| Case or correction | `proposals/<date>-<slug>/` |

- One type of contribution per pull request. Add files; never change published ones.
- Everything else belongs to the maintainers, including datasets, scorer, suites, schemas, workflows and leaderboard.
- Follow the [privacy rules](RULES.md#synthetic-data-and-privacy). Never submit real data, weights, secrets or paths from a personal computer.
- Never look for the private holdout or its answers. Do not read the references of a public suite to improve a candidate.
- Read an adapter before running it.

Before opening the pull request, run `bench validate --changed`. Report the command, its output, the limits and any failure in the [template](templates/pull_request_template.md).

# OnDevice Med AI methodology

[OnDevice Med AI](https://github.com/ondevice-med-ai) builds medical AI that runs on people's own devices. This repository holds what its benchmarks share: the rules, the file formats and the `bench` command. It contains no results: each benchmark publishes its own.

**Benchmark first, adoption after.** A model or method that a benchmark measures enters the app only after it wins a [reference comparison](RULES.md#adoption) on synthetic data. Packages without a benchmark have their own tests.

| Benchmark | Task | Stage |
| --- | --- | --- |
| [`bench-lab-reports`](https://github.com/ondevice-med-ai/bench-lab-reports) | Read lab values from PDFs, images and simulated scans | First results published; next dataset in design |
| [`bench-dictation`](https://github.com/ondevice-med-ai/bench-dictation) | Write down what a clinician dictates | Open to new models |
| `bench-patient-assistant` | Answer patients' questions from their own records | Design, not public yet |
| Visit audio | Transcribe visits and draft notes | In preparation |

Three packages for the app live in their own repositories and do not use the `bench` format:

| Package | Purpose | Stage |
| --- | --- | --- |
| [`lab-reader`](https://github.com/ondevice-med-ai/lab-reader) | Read the results printed in a PDF report and mark the rows to check | Released |
| [`lab-normaliser`](https://github.com/ondevice-med-ai/lab-normaliser) | Recognise the same lab test under different names | Released |
| [`dicom-viewer`](https://github.com/ondevice-med-ai/dicom-viewer) | Read and show medical images | Specification ready, not usable yet |

The [registry](registry.yml) lists every building block of the apps and its benchmark, if it has one.

## Start here

- **To contribute:** choose a repository above and start from its README. You do not need to write code: a doubt or a wrong example in an issue is useful too. `bench-lab-reports` is in its design stage: it accepts studies and synthetic cases through the [contribution flows](BENCHMARK_STANDARD.md#contribution-flows). New methods can be submitted once its next dataset and scorer are ready.
- **With a coding agent:** point it to [AGENTS.md](AGENTS.md).
- **To understand the results:** read the [rules](RULES.md) and the [leaderboard labels](BENCHMARK_STANDARD.md#leaderboard).
- **To design a benchmark:** read the [standard](BENCHMARK_STANDARD.md) and the [domain guides](guides/README.md).

## Try the example

You need [uv](https://docs.astral.sh/uv/) and Git.

```sh
uv sync
uv run bench --root example run alias-table/r1 --suite toy-dev-v1 --device my-laptop --handle my-name
```

## Versions

Releases use tags such as `v0.1.0`. Each `bench-*` repository pins one in `bench.yaml` and `pyproject.toml`. Changes are listed in the [changelog](CHANGELOG.md).

## Contact

Questions or ideas: [matteo.lai.97@gmail.com](mailto:matteo.lai.97@gmail.com). For errors and proposals, please open an issue, so that others can see it. **Never send patient data**, by email or in an issue.

---

Code is under [Apache-2.0](LICENSE). Text and synthetic data are under [CC BY 4.0](LICENSES/CC-BY-4.0.txt).

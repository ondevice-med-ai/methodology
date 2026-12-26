# Benchmark rules

## Synthetic data and privacy

Use only synthetic inputs, references and examples. Clinical records, patient material and recordings of real visits are not allowed, even if de-identified. The printed name, unit, specimen or section title of a lab test may be reported on its own, without results, dates, people or laboratories. Remove metadata such as EXIF from photos of synthetic reports. Check generated content and attachments for identifiers, secrets and paths from your computer. Never commit model weights; reference them by immutable revision and digest.

## Dataset splits

| Split | Answers | Use |
| --- | --- | --- |
| `dev` | Public | Development and tuning. Results stay local or go into a study. |
| `public` | Public | Community results on the leaderboard. |
| Private holdout | Kept by the maintainer | Reference comparisons. |

The splits do not overlap, and variants of the same content belong to one split. Freeze the holdout before using it. When a new dataset version replaces it, publish the old one with its answers.

## Evidence classes

| Class | Meaning |
| --- | --- |
| `dev` | Used for development or tuning. |
| `retrospective` | Measured on cases whose answers were already public. All community runs are in this class. |
| `blind` | Measured on a private holdout. The predictions were locked before their author or operator could see the answers. |
| `external` | Taken from another setup. Cite the source and the differences. |

A maintainer who has seen the answers cannot tune or choose a candidate and call its result blind. Publish the digest of the locked predictions before scoring them.

## Comparability and reproducibility

Compare quality only within the same suite. Compare times only on the same device, software and settings. Always show how many cases were planned, including failures.

A reproduction runs the original candidate again from the inputs. Scoring saved predictions a second time is not a reproduction. A rerun on different hardware can confirm quality, but not speed.

Publish negative results, failures, abstentions and disagreements too.

## Adoption

A model or method that a benchmark measures enters the app only after a reference comparison published in `evaluations/`:

1. Before running anything, publish a plan. It names the component in use, the challengers, the suite, the device and software, the number of repeats, the tolerances and the rule for winning.
2. Run every candidate under the same conditions. Record every attempt, including failed and excluded ones, with the reason.
3. Publish the decision and apply the rule as written. If no candidate meets it, nothing is adopted.

A plan and a decision written as short documents are enough until the first comparison shows which fields need a schema.

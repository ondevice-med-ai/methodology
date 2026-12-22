# Domain guides

The [rules](../RULES.md) and the [standard](../BENCHMARK_STANDARD.md) apply to every benchmark. A guide adds what is specific to one kind of input or task. Each `TASK.md` links the guides it follows.

No guide is written yet. Each one will be drafted with the first benchmark that needs it.

| Guide | Covers | Needed for |
| --- | --- | --- |
| `normalisation` | Names and units matched to shared concepts | `bench-normalisation` |
| `document-reading` | Native PDFs, scans and photos of documents | `bench-lab-reports` |
| `record-questions` | Answers grounded in a patient's record | `bench-patient-assistant` |
| `clinical-audio` | Transcription and speaker attribution | Visit audio |
| `clinical-text` | Summaries and draft notes | Pre-visit and post-visit reports |
| `medical-images` | X-rays, scans and clinical photos, starting with linking an image to its report | Image linking |
| `longitudinal-data` | Sensor data and values over time | Trends |

A photo of a report is a document to read. An X-ray is a medical image. They need different metrics, controls and data, so they have separate guides.

## What a guide contains

1. **Scope:** inputs, outputs and what is left out.
2. **Metrics:** definitions, denominators and errors that count as critical.
3. **Typical failures:** with a synthetic example of each.
4. **Controls:** cases that every suite must include, such as empty, unreadable or unanswerable inputs.
5. **Synthetic data:** how to generate it, what must stay in one split, and how it differs from real data.
6. **Checklist:** what to settle in `TASK.md` before opening to candidates.

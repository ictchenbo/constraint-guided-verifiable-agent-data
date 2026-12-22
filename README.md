# Constraint-Guided Verifiable Agent Data

Source code and reproducibility materials for constraint-guided, verifiable agent data collection.

## Repository layout

- `paper/` contains the latest LaTeX source and bibliography files. The current manuscript source is `agentic_open_source_collection_en_v16.tex`.
- `supplement/` contains replay data, audit records, and offline verification scripts.

## Offline verification

From the repository root, run:

```bash
python -B supplement/verify.py
```

The verifier uses only the Python standard library and checks the included SHA-256 manifest and reported numerical results.

Full replay requires the original runtime, snapshots, task inputs, and dependencies. Those runtime inputs and credentials are not included in this repository.

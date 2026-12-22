# Numerical results and source-consistency audit

## Offline verification

From the extracted supplement directory, run `python -B verify.py` with Python 3.10 or later. The verifier uses only the standard library. It checks the SHA-256 manifest, reconstructs the counts for Tables 2–7, and exits with a nonzero status if any checked condition fails. Table 1 summarizes related work.

## Table 7

| Collector | Clean accepted | Mutations rejected | Misbindings accepted | Misbindings detected |
|---|---:|---:|---:|---:|
| Search | 8/8 | 8/8 | 4/4 | 0/4 |
| List | 40/40 | 40/40 | 20/20 | 0/20 |
| Detail | 12/12 | 12/12 | 6/6 | 0/6 |
| Total | 60/60 | 60/60 | 30/30 | 0/30 |

An accepted misbinding is a missed error. The collector and the diagnostic shared the altered title mapping. All 30 controls passed with zero mismatches against that mapping.

The 60 rows in `record_consistency_v2.json` are keyed by task and snapshot. Both snapshots include clean outputs and post-collection mutations. On 20260614, `config_misbinding_tested` is false and the other two misbinding fields are null. On 20260811, it is true. Count `config_misbinding_pass` and inspect `config_misbinding_mismatches` only for tested rows. The verifier compares row-level results with the per-collector summary and with the page metadata in `html.jsonl`.

The title substitutes for the diagnostic were snippets on four search pages, submission ages on four Hacker News lists, prices on 16 book lists and descriptions on six book details. Table 6 evaluates a separate page-wide gate that uses prices on those six detail pages. It recovered 26/30 wrong-title cases. The four false accepts were all Hacker News lists. The two experiments share tasks but differ in six substitutions.

## Files and replay

The report, replay script and `verification/` implementation are byte-for-byte copies from the original supplement containing the misbinding controls (v10). The SHA-256 digest of the report is `4a8aa96061271028940dceb3beff072b23131402cb12b74b1adc214c6f80d368`. The file of the same name in v13 lacked the control fields and should not be used for Table 7.

The five JSON Lines files cover configuration requests, HTML and API replay, historical execution and controlled faults. `provenance.json` identifies the source logs. The included page-wide audit records aggregate outcomes. Offline verification requires no page bodies or network access.

Full replay requires a local installation of the runtime and its dependencies, the original snapshots and the task inputs. Regenerating the page-wide audit also requires the original replay and stress logs. With those inputs available, replace FRAMEWORK_ROOT with the local framework directory and use separate output paths.

    python -B run_archive_consistency_v2.py --framework-root FRAMEWORK_ROOT --output replay.json
    python -B ex33_independent_validation_audit.py --framework-root FRAMEWORK_ROOT --output gate.json

Compare these outputs with `record_consistency_v2.json` and `ex33_independent_validation_audit_v2.json`, respectively. Compare parsed JSON if line endings differ. The supplement excludes the runtime, source pages, API payloads, raw model responses and credentials.

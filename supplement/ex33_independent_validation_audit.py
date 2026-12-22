"""Offline audit for mapping-independent validation evidence.

中文注释：只读取已归档的 ex30/ex31 结果，不访问网络，不改变原始结果。
"""
from __future__ import annotations
import argparse
import json
from collections import Counter
from pathlib import Path


def load_jsonl(path: Path) -> list[dict]:
    try:
        with path.open(encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"无法读取归档结果 {path}: {exc}") from exc


def build_report(results_dir: Path) -> dict:
    replay = load_jsonl(results_dir / "ex30_archive_replay_v1.jsonl")
    stress = load_jsonl(results_dir / "ex31_gate_stress_v1.jsonl")
    tasks = sorted({row["task_id"] for row in replay})
    host_by_task = {row["task_id"]: row["host"] for row in replay}
    if len(host_by_task) != len(tasks):
        raise RuntimeError("ex30 中存在缺少 host 或重复 task_id")
    hosts = sorted(set(host_by_task.values()))
    wrong_title = [row for row in stress if row["case"] == "wrong_field" and row["policy"] == "page_title"]
    if not wrong_title:
        raise RuntimeError("归档压力测试中没有找到 wrong_field/page_title 案例")
    restored = sum(row["status"] == "rolled_back" for row in wrong_title)
    accepted = sum(row["status"] == "accepted" for row in wrong_title)
    clean = [row for row in stress if row["case"] == "clean" and row["policy"] == "page_title"]
    missing = [row for row in stress if row["case"] == "missing_field" and row["policy"] == "page_title"]
    dom = [row for row in stress if row["case"] == "dom_drift" and row["policy"] == "page_title"]
    by_host = Counter(host_by_task[row["task_id"]] for row in wrong_title)
    return {
        "protocol": "ex30_archive_replay_v1 + ex31_gate_stress_v1",
        "mapping_independent_layer": {
            "evidence": ["page-wide title presence"],
            "wrong_title_cases": len(wrong_title),
            "wrong_title_rolled_back": restored,
            "wrong_title_false_accepts": accepted,
            "detection_rate": restored / len(wrong_title),
            "clean_acceptance": sum(row["status"] == "accepted" for row in clean) / len(clean),
            "missing_field_rollback": sum(row["status"] == "rolled_back" for row in missing) / len(missing),
            "dom_drift_review": sum(row["status"] == "review" for row in dom) / len(dom),
            "wrong_title_by_host": dict(by_host),
        },
        "paired_replay": {
            "tasks": len(tasks), "page_instances": 60,
            "sites": hosts, "methods": sorted({row["method"] for row in replay}),
        },
        "limitations": [
            "The page-wide title check supplies external evidence but does not certify record-level title ownership.",
            "Paired snapshots and record references are replay inputs and a separate audit, not additional independent gates.",
            "No second-model result or completed natural-production-fault replay is included.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit archived independent-evidence counts")
    parser.add_argument("--framework-root", type=Path, help="framework-v3 root")
    parser.add_argument("--output", type=Path, help="JSON output path")
    args = parser.parse_args()
    script_root = Path(__file__).resolve().parents[1]
    results_dir = (args.framework_root / "experiments" / "results") if args.framework_root else script_root / "results"
    output = args.output or results_dir / "ex33_independent_validation_audit_v1.json"
    try:
        report = build_report(results_dir)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, RuntimeError) as exc:
        print(f"audit failed: {exc}")
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""在 framework-v3 的真实归档页面上评估来源一致性诊断及配置错绑控制。"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from copy import deepcopy
from pathlib import Path


def _framework_imports(framework_root: Path):
    """仅从用户指定的本地基线导入离线回放工具。"""

    sys.path.insert(0, str(framework_root))
    from experiments.archive_reference import DATES, manifest
    from experiments.ex30_archive_replay import execute, site_template
    from experiments.ex29_config_audit import load_inputs
    from src.executor.generic_operator import GenericCollectorOperator

    return DATES, manifest, execute, site_template, GenericCollectorOperator, load_inputs


def _swap_titles(records: list[dict]) -> list[dict]:
    """构造字段错配故障输出，不改变任何来源页面。"""

    result = deepcopy(records)
    if len(result) > 1 and all("title" in row for row in result):
        values = [row["title"] for row in result]
        for index, row in enumerate(result):
            row["title"] = values[(index + 1) % len(values)]
    elif result and "title" in result[0] and "description" in result[0]:
        # 详情页只有一条记录，用同一记录内的字段错配覆盖多记录循环错配。
        result[0]["title"], result[0]["description"] = (
            result[0]["description"], result[0]["title"]
        )
    return result


def _misbind_title(config: dict, kind: str, host: str) -> dict:
    """在采集前把标题映射改到另一个页面字段，构造自洽错配控制。"""

    mutated = deepcopy(config)
    params = mutated.setdefault("runtime_params", {})
    selectors = params.setdefault("selectors", {})
    mappings = params.setdefault("field_mappings", {})
    if kind == "search":
        selectors["title_selector"] = selectors.get("snippet_selector", ".result-snippet")
    elif kind == "detail":
        mappings["title"] = mappings.get("description", "#product_description + p")
    elif "news.ycombinator.com" in host:
        mappings["title"] = ".age"
    else:
        mappings["title"] = mappings.get("price", ".price_color")
    return mutated


async def run(framework_root: Path) -> dict:
    """执行真实页面回放并写出汇总数据。"""

    from verification.source_consistency import verify_source_consistency

    dates, manifest, execute, site_template, operator_type, load_inputs = _framework_imports(framework_root)
    task_map, _ = load_inputs()
    rows: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        operator = operator_type(output_dir=tmp)
        for task_id, files in manifest():
            # 只用当前页面结构创建配置，不把参考答案传入验证器。
            task = task_map[task_id]
            pages = [path.read_text(encoding="utf-8") for path in files]
            config = site_template(pages[0], task["source_url"], task["constraints"].get("keyword"))
            if config is None:
                raise RuntimeError(f"no local template for {task_id}")
            for period, page in zip(dates, pages, strict=True):
                output = await execute(config, page, task, operator)
                clean = verify_source_consistency(output["records"], page, config, task["fields"])
                faulty_records = _swap_titles(output["records"])
                faulty = verify_source_consistency(faulty_records, page, config, task["fields"])
                # 只在第二快照上测试配置级错配，避免把两类故障混为一谈。
                misbound_pass = None
                misbound_mismatches = None
                if period == dates[-1]:
                    misbound_config = _misbind_title(config, task["collector_type"], task["source_url"].split("/")[2])
                    misbound_output = await execute(misbound_config, page, task, operator)
                    misbound = verify_source_consistency(
                        misbound_output["records"], page, misbound_config, task["fields"]
                    )
                    misbound_pass = misbound.passed
                    misbound_mismatches = misbound.mismatch_count
                rows.append({
                    "task_id": task_id,
                    "period": period,
                    "host": task["source_url"].split("/")[2],
                    "kind": task["collector_type"],
                    "clean_pass": clean.passed,
                    "clean_mismatches": clean.mismatch_count,
                    "fault_injected": faulty_records != output["records"],
                    "fault_pass": faulty.passed,
                    "fault_mismatches": faulty.mismatch_count,
                    "fault_alignment_ok": faulty.alignment_ok,
                    "config_misbinding_tested": misbound_pass is not None,
                    "config_misbinding_pass": misbound_pass,
                    "config_misbinding_mismatches": misbound_mismatches,
                    "records": len(output["records"]),
                })
    return {"rows": rows}


def summarize(rows: list[dict]) -> dict:
    """按页面类型汇总，不使用参考答案判断验证器结果。"""

    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["kind"], []).append(row)
    result: dict[str, dict] = {}
    for kind, group in groups.items():
        injected = [row for row in group if row["fault_injected"]]
        result[kind] = {
            "pages": len(group),
            "clean_pass": sum(row["clean_pass"] for row in group),
            "clean_fail": sum(not row["clean_pass"] for row in group),
            "fault_pages": len(injected),
            "fault_rejected": sum(not row["fault_pass"] for row in injected),
            "fault_accepted": sum(row["fault_pass"] for row in injected),
            "fault_mismatch_total": sum(row["fault_mismatches"] for row in injected),
            "misbinding_cases": sum(row["config_misbinding_tested"] for row in group),
            "misbinding_accepted": sum(row["config_misbinding_pass"] is True for row in group),
            "misbinding_rejected": sum(row["config_misbinding_tested"] and row["config_misbinding_pass"] is False for row in group),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--framework-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("reports/archive_consistency_v2.json"))
    args = parser.parse_args()
    payload = asyncio.run(run(args.framework_root))
    payload["summary"] = summarize(payload["rows"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

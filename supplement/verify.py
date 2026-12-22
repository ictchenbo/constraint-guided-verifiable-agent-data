"""Recompute the numerical tables from outcome rows using Python 3.10+."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

BASE = Path(__file__).resolve().parent


def require(value, message):
    if not value:
        raise ValueError(message)


def read(name, keys, size):
    path = BASE / (name + ".jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    require(len(rows) == size == len({tuple(r[k] for k in keys) for r in rows}), name)
    return rows


def main():
    for name, expected in json.loads((BASE / "hashes.json").read_text(encoding="utf-8")).items():
        require(sha256((BASE / name).read_bytes()).hexdigest() == expected, name)
    a = read("configurations", ["method", "task_id"], 414)
    b = read("html", ["method", "task_id", "period"], 600)
    c = read("api", ["method", "task_id"], 130)
    d = read("faults", ["policy", "case", "task_id"], 360)
    live = read("historical", ["task_id"], 80)
    print("Tables 2 and 3")
    truth = {r["task_id"]: r["reference"] for r in a}
    require(len(truth) == 138 and all(truth[r["task_id"]] == r["reference"] for r in a), "labels")
    print(Counter(truth.values()))
    for method in sorted({r["method"] for r in a}):
        rows = [r for r in a if r["method"] == method]
        require(len(rows) == 138, "unpaired method")
        correct = [r for r in rows if r["predicted"] == r["reference"]]
        f1 = []
        for label in sorted(set(truth.values())):
            tp = sum(r["reference"] == label for r in correct)
            f1.append(2 * tp / (sum(r["predicted"] == label for r in rows)
                                + sum(r["reference"] == label for r in rows)))
        print(method, len(correct), round(mean(f1), 4),
              *[sum(not r[k] for r in rows) for k in ("schema_errors", "bound_errors", "adapted_errors")],
              sum(not r["adapted_errors"] for r in correct))
        print("Predicted", Counter(r["predicted"] for r in rows))
        print("Bound errors", Counter(e for r in rows for e in r["bound_errors"]))
    print("Historical execution", sum(r["run_success"] for r in live),
          sum(r["passed"] and r["run_success"] for r in live))
    print("Table 4: period, method, hits, total, mean, exact, pass, false, fetched")
    for key in sorted({(r["period"], r["method"]) for r in b}):
        rows = [r for r in b if (r["period"], r["method"]) == key]
        require(len(rows) == 30, "incomplete HTML pairing")
        print(*key, sum(r["hits"] for r in rows), sum(r["total"] for r in rows),
              round(mean(r["hits"]/r["total"] for r in rows), 4),
              sum(r["exact"] for r in rows), sum(r["gate"] for r in rows),
              sum(r["gate"] and not r["exact"] for r in rows), sum(r["fetched"] for r in rows))
        if key[1] == "ours_adapt":
            for host in sorted({r["host"] for r in rows}):
                subset = [r for r in rows if r["host"] == host]
                print(host, len(subset), sum(r["hits"] for r in subset), sum(r["total"] for r in subset))
    tasks = {r["task_id"] for r in b}
    require(len(tasks) == 30, "unexpected HTML sample")
    for tid in tasks:
        rows = [r for r in b if r["task_id"] == tid]
        for method in {r["method"] for r in b}:
            require(len({r["config_id"] for r in rows if r["method"] == method}) == 1, "config drift")
        for date in ("20260614", "20260811"):
            require(len({r["page_sha256"] for r in rows if r["period"] == date}) == 1, "input differs")
    print("Changed references", len({r["task_id"] for r in b if r["reference_changed"]}))
    print("Table 5: method, hits, total, exact, pass, false")
    for method in sorted({r["method"] for r in c}):
        rows = [r for r in c if r["method"] == method]
        require(len(rows) == 10, "missing API tasks")
        print(method, sum(r["hits"] for r in rows), sum(r["total"] for r in rows),
              sum(r["exact"] for r in rows), sum(r["gate"] for r in rows),
              sum(r["gate"] and not r["exact"] for r in rows))
        if method == "ours_source_names":
            print({r["task_id"]: sorted({x[1] for x in r["mismatches"]}) for r in rows if not r["exact"]})
    require(all(r["gate"] == (r["quality"] >= 0.60) for r in b+c), "score threshold")
    print("Table 6: fault, score/fields/title false acceptances, title restorations, reviews")
    for case in ("clean", "missing_field", "wrong_field", "dom_drift"):
        rows = [r for r in d if r["case"] == case]
        title = [r for r in rows if r["policy"] == "page_title"]
        require(len(rows) == 90 and {r["task_id"] for r in title} == tasks, "fault pairing")
        print(case, *[sum(r["policy"] == policy and r["status"] == "accepted"
                          and not r["before_exact"] for r in rows)
                      for policy in ("quality", "contract", "page_title")],
              sum(r["status"] == "rolled_back" and r["exact"] and not r["before_exact"] for r in title),
              sum(r["status"] == "review" for r in title))
        print("Score distribution", Counter(r["before_score"] for r in title))
    for tid in tasks:
        pair = {r["case"]: r for r in d if r["policy"] == "quality" and r["task_id"] == tid}
        good, bad = pair["clean"], pair["wrong_field"]
        require(good["before_exact"] and not bad["before_exact"], tid)
        require(good["before_score"] == bad["before_score"] == 0.9, tid)
    print("Verified all 30 paired score equalities.")
    # 按任务和快照连接，避免从任务编号前缀推断站点。
    pages = {(r["task_id"], r["period"]): (r["host"], r["kind"])
             for r in b if r["method"] == "template"}
    require(len(pages) == 60, "template coverage")
    wrong = [r for r in d if r["case"] == "wrong_field" and r["policy"] == "page_title"]
    hosts = Counter(pages[r["task_id"], "20260811"][0] for r in wrong)
    escaped = [r for r in wrong if r["status"] == "accepted"]
    audit = json.loads((BASE / "ex33_independent_validation_audit_v2.json").read_text(encoding="utf-8"))
    gate = audit["mapping_independent_layer"]
    require(hosts == gate["wrong_title_by_host"] and len(wrong) == gate["wrong_title_cases"] == 30,
            "wrong-title host coverage")
    require(sum(r["status"] == "rolled_back" and r["exact"] for r in wrong)
            == gate["wrong_title_rolled_back"] == 26, "wrong-title restorations")
    require(len(escaped) == gate["wrong_title_false_accepts"] == 4 and
            all(pages[r["task_id"], "20260811"][0] == "news.ycombinator.com"
                and not r["before_exact"] for r in escaped), "Hacker News escapes")
    print("Table 6: false accepts on Hacker News", sorted(r["task_id"] for r in escaped))
    report = json.loads((BASE / "record_consistency_v2.json").read_text(encoding="utf-8"))
    rows = report["rows"]
    require(len(rows) == 60 and {(r["task_id"], r["period"]) for r in rows} == set(pages),
            "Table 7: missing or duplicate page")
    for r in rows:
        key = (r["task_id"], r["period"])
        require((r["host"], r["kind"]) == pages[key], f"page metadata {key}")
        require(r["clean_pass"] is True and r["clean_mismatches"] == 0, f"clean {key}")
        require(r["fault_injected"] is True and r["fault_pass"] is False and
                r["fault_alignment_ok"] is True and r["fault_mismatches"] > 0, f"mutation {key}")
        # 第一快照未执行错绑控制，空值不能计作拒绝。
        tested = r["period"] == "20260811"
        require(r["config_misbinding_tested"] is tested, f"misbinding period {key}")
        require(r["config_misbinding_pass"] is (True if tested else None), f"misbinding pass {key}")
        count = r["config_misbinding_mismatches"]
        require((type(count) is int and count == 0) if tested else count is None,
                f"misbinding mismatch count {key}")
    print("Table 7: clean accepted, mutations rejected, misbindings accepted, misbindings detected")
    expected = {"search": 4, "list": 20, "detail": 6}
    require(set(report["summary"]) == set(expected), "collector types")
    for kind, n in expected.items():
        group = [r for r in rows if r["kind"] == kind]
        controls = [r for r in group if r["config_misbinding_tested"]]
        require(len(group) == 2*n and len(controls) == n, f"denominators {kind}")
        summary = dict(pages=len(group), clean_pass=sum(r["clean_pass"] for r in group),
                       clean_fail=0, fault_pages=len(group), fault_accepted=0,
                       fault_rejected=sum(not r["fault_pass"] for r in group),
                       fault_mismatch_total=sum(r["fault_mismatches"] for r in group),
                       misbinding_cases=len(controls),
                       misbinding_accepted=sum(r["config_misbinding_pass"] for r in controls),
                       misbinding_rejected=sum(not r["config_misbinding_pass"] for r in controls))
        require(report["summary"][kind] == summary, f"Table 7 summary {kind}")
        print(kind, f"{summary['clean_pass']}/{2*n}", f"{summary['fault_rejected']}/{2*n}",
              f"{summary['misbinding_accepted']}/{n}", f"{summary['misbinding_rejected']}/{n}")
    controls = [r for r in rows if r["config_misbinding_tested"]]
    accepted = sum(r["config_misbinding_pass"] for r in controls)
    print("Total", f"{sum(r['clean_pass'] for r in rows)}/{len(rows)}",
          f"{sum(not r['fault_pass'] for r in rows)}/{len(rows)}",
          f"{accepted}/{len(controls)}", f"{len(controls)-accepted}/{len(controls)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        raise SystemExit(f"Verification failed: {exc}") from exc
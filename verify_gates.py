# -*- coding: utf-8 -*-
"""verify_gates.py — per-AC verification gates (pytest-subset mode).

每条 AC 跑一个聚焦 pytest 子集，报告真实 pytest summary 行；exit 0 仅当全过。
GATES 表按本单验收标准填（AC 描述 -> 测试节点名列表）。
"""
from __future__ import annotations

import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PY = sys.executable
GATES = [
    (
        "AC1: duplicate scans produce no duplicate check-in records (check script output)",
        ["tests/test_checks.py::test_ac1_duplicate_scans_no_duplicate_records"],
    ),
    (
        "AC2: all cancelled tickets rejected",
        ["tests/test_checks.py::test_ac2_all_cancelled_tickets_rejected"],
    ),
    (
        "AC3: report states whether check-in API P95 is below 500 ms",
        [
            "tests/test_checks.py::test_ac3_report_states_p95_and_verdict",
            "tests/test_checks.py::test_interaction_records_written_correctly",
        ],
    ),
]


def main() -> None:
    ok_all = True
    for name, tests in GATES:
        nodeids = list(tests)
        r = subprocess.run([PY, "-m", "pytest", "-q", "--tb=short", *nodeids],
                           capture_output=True, text=True)
        lines = (r.stdout or "").strip().splitlines()
        summary = lines[-1] if lines else "(no output)"
        ok = r.returncode == 0
        ok_all = ok_all and ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}\n       {summary}")
    print("=" * 60)
    print("ALL GATES:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()

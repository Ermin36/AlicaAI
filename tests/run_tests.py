#!/usr/bin/env python3
"""Прогон тестов по одному с жёстким таймаутом на каждый.

Принцип: никаких бесконечных циклов. Всего тестов N, каждый получает
не больше TIMEOUT секунд, значит общий бюджет ограничен сверху
N * TIMEOUT и гарантированно завершается. Зависший тест убивается
вместе со всей своей группой процессов (killpg), а не остаётся висеть.

Использование:
    python tests/run_tests.py                 # таймаут по умолчанию 20 с
    PGKIT_TEST_TIMEOUT=5 python tests/run_tests.py
    python tests/run_tests.py --timeout 5
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class Result:
    test_id: str
    status: str  # OK / SKIP / FAIL / TIMEOUT
    elapsed: float
    tail: str = ""


def collect_tests(root: str) -> list[str]:
    """Собрать id всех тестов через pytest --collect-only."""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
    )
    ids = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("tests/") and "::" in line:
            ids.append(line)
    return ids


def run_one(test_id: str, timeout: float) -> Result:
    cmd = [
        sys.executable, "-m", "pytest", test_id,
        "-q", "--no-header", "-p", "no:cacheprovider", "--disable-warnings",
    ]
    started = time.monotonic()
    proc = subprocess.Popen(
        cmd,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,  # отдельная группа процессов для надёжного kill
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        return Result(test_id, "TIMEOUT", time.monotonic() - started,
                      tail=f"Тест не уложился в {timeout:g} с и был убит")

    elapsed = time.monotonic() - started
    if proc.returncode == 0:
        status = "SKIP" if " skipped" in out or "skipped" in out.splitlines()[-1:] else "OK"
        return Result(test_id, status, elapsed)
    return Result(test_id, "FAIL", elapsed, tail=out[-2000:])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float,
                        default=float(os.environ.get("PGKIT_TEST_TIMEOUT", "20")),
                        help="бюджет на один тест, секунд")
    args = parser.parse_args()

    tests = collect_tests(ROOT)
    if not tests:
        print("Тесты не найдены")
        return 2

    budget = len(tests) * args.timeout
    print(f"Найдено тестов: {len(tests)}; бюджет на тест: {args.timeout:g} с; "
          f"верхняя граница общего времени: {budget:.0f} с")
    print("-" * 72)

    counts = {"OK": 0, "SKIP": 0, "FAIL": 0, "TIMEOUT": 0}
    for index, test_id in enumerate(tests, 1):
        result = run_one(test_id, args.timeout)
        counts[result.status] += 1
        print(f"[{index}/{len(tests)}] {result.status:<7} {result.elapsed:5.1f}с  {result.test_id}")
        if result.tail:
            for row in result.tail.strip().splitlines()[-12:]:
                print(f"         | {row}")

    print("-" * 72)
    print(f"Итог: OK={counts['OK']}  SKIP={counts['SKIP']}  "
          f"FAIL={counts['FAIL']}  TIMEOUT={counts['TIMEOUT']}")
    return 0 if counts["FAIL"] == 0 and counts["TIMEOUT"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

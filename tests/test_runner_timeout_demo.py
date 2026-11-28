"""Демонстрация защиты раннера от зависаний.

Обычно оба теста проходят мгновенно. Если запустить раннер в
демо-режиме (PGKIT_DEMO_HANG=1) с коротким таймаутом, второй тест
"зависнет" — и раннер обязан убить его по таймауту, а не ждать вечно.
"""

import os
import time


def test_timeout_budget_is_positive():
    # таймаут задан и положителен: прогон не может длиться вечно
    timeout = float(os.getenv("PGKIT_TEST_TIMEOUT", "20"))
    assert timeout > 0


def test_hangs_only_in_demo_mode():
    if os.getenv("PGKIT_DEMO_HANG") == "1":
        time.sleep(999)  # намеренно; раннер обязан прервать это по таймауту

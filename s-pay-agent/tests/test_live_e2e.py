import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.live_e2e
def test_live_order_path() -> None:
    if os.getenv("S_PAY_AGENT_RUN_LIVE_E2E") != "1":
        pytest.skip("set S_PAY_AGENT_RUN_LIVE_E2E=1 to call real dependencies")
    order_id = os.getenv("S_PAY_AGENT_E2E_ORDER_ID")
    if not order_id:
        pytest.fail("S_PAY_AGENT_E2E_ORDER_ID must identify an existing order")

    script = Path(__file__).resolve().parents[1] / "scripts" / "live_e2e.py"
    result = subprocess.run(
        [sys.executable, str(script), "--order-id", order_id],
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert result.returncode == 0, f"live E2E failed\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"


@pytest.mark.live_e2e
def test_live_confirmed_order_lifecycle() -> None:
    if os.getenv("S_PAY_AGENT_RUN_LIVE_E2E") != "1":
        pytest.skip("set S_PAY_AGENT_RUN_LIVE_E2E=1 to call real dependencies")
    order_ids = {
        "--completed-order-id": os.getenv("S_PAY_AGENT_E2E_COMPLETED_ORDER_ID"),
        "--refund-order-id": os.getenv("S_PAY_AGENT_E2E_REFUND_ORDER_ID"),
        "--pending-order-id": os.getenv("S_PAY_AGENT_E2E_PENDING_ORDER_ID"),
    }
    if not all(order_ids.values()):
        pytest.skip("set three post-audit S_PAY_AGENT_E2E_*_ORDER_ID values")

    script = Path(__file__).resolve().parents[1] / "scripts" / "verify_order_lifecycle.py"
    command = [sys.executable, str(script), "--require-shadow-match"]
    for argument, order_id in order_ids.items():
        command.extend([argument, order_id or ""])
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"lifecycle E2E failed\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"

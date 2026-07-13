"""Verify three post-audit orders through the running read-only Agent service."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from live_e2e import request_json


PENDING_CODES = {
    "PAYMENT_PENDING",
    "GROUP_WAITING_MEMBERS",
    "GROUP_EXPIRED",
    "DOWNSTREAM_CONSUME_STUCK",
    "DOWNSTREAM_PROCESSING",
    "NOTIFY_FAILED",
    "NOTIFY_PENDING",
    "NOTIFY_PENDING_STUCK",
    "NOTIFY_RETRYING",
    "REFUND_DOWNSTREAM_STUCK",
    "REFUND_NOTIFY_FAILED",
    "REFUND_NOTIFY_PENDING",
    "REFUND_NOTIFY_PENDING_STUCK",
    "REFUND_NOTIFY_RETRYING",
    "REFUND_PROCESSING",
}


def diagnose(base_url: str, order_id: str) -> dict[str, Any]:
    result = request_json(base_url, "/diagnose", "POST", {"order_id": order_id})
    if not isinstance(result, dict):
        raise RuntimeError(f"diagnose response for {order_id} is not an object")
    return result


def summary(case: str, order_id: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "case": case,
        "order_id": order_id,
        "outcome": result.get("outcome"),
        "diagnosis_code": result.get("diagnosis_code"),
        "current_stage": result.get("current_stage"),
        "order_path": (result.get("order_path") or {}).get("state"),
        "downstream_verification": result.get("downstream_verification"),
        "shadow_comparison": result.get("shadow_comparison"),
        "missing_evidence": result.get("missing_evidence", []),
    }


def confirmed(result: dict[str, Any], code: str) -> bool:
    return (
        result.get("diagnosis_code") == code
        and result.get("outcome") == "DIAGNOSED"
        and (result.get("order_path") or {}).get("state") == "complete"
        and (result.get("downstream_verification") or {}).get("status") == "CONFIRMED"
    )


def shadow_matches(result: dict[str, Any]) -> bool:
    comparison = result.get("shadow_comparison")
    return isinstance(comparison, dict) and comparison.get("matches_model") is True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--completed-order-id", required=True)
    parser.add_argument("--refund-order-id", required=True)
    parser.add_argument("--pending-order-id", required=True)
    parser.add_argument(
        "--base-url",
        default=os.getenv("S_PAY_AGENT_E2E_BASE_URL", "http://127.0.0.1:8808"),
    )
    parser.add_argument(
        "--require-shadow-match",
        action="store_true",
        help="Require normalized model and legacy comparisons to agree for every case",
    )
    args = parser.parse_args()

    readiness = request_json(args.base_url, "/ready", "GET", None)
    if readiness.get("status") != "ready":
        print(json.dumps({"ready": readiness}, ensure_ascii=False, indent=2))
        return 2

    cases = [
        ("team_success", args.completed_order_id),
        ("team_refund", args.refund_order_id),
        ("pending_or_failed", args.pending_order_id),
    ]
    results = {case: diagnose(args.base_url, order_id) for case, order_id in cases}
    print(
        json.dumps(
            [summary(case, order_id, results[case]) for case, order_id in cases],
            ensure_ascii=False,
            indent=2,
        )
    )

    if not confirmed(results["team_success"], "ORDER_COMPLETED"):
        return 3
    if not confirmed(results["team_refund"], "REFUND_COMPLETED"):
        return 4
    pending = results["pending_or_failed"]
    if (
        pending.get("diagnosis_code") not in PENDING_CODES
        or (pending.get("downstream_verification") or {}).get("status") == "CONFIRMED"
    ):
        return 5
    if args.require_shadow_match and not all(shadow_matches(result) for result in results.values()):
        return 6
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc

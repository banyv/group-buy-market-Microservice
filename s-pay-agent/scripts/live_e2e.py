"""Run an explicit real-order E2E check against an already running S Pay Agent."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_json(base_url: str, path: str, method: str, payload: dict[str, Any] | None) -> Any:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    token = os.getenv("S_PAY_AGENT_AUTH_SECRET")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    operator_id = os.getenv("S_PAY_AGENT_E2E_OPERATOR_ID", "live-e2e")
    headers["X-Operator-Id"] = operator_id
    request = Request(f"{base_url.rstrip('/')}{path}", data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=120) as response:  # noqa: S310 - configured local agent URL
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{path} returned HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"cannot reach {base_url}: {exc.reason}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order-id", required=True, help="Existing mall order id to diagnose")
    parser.add_argument(
        "--base-url",
        default=os.getenv("S_PAY_AGENT_E2E_BASE_URL", "http://127.0.0.1:8808"),
        help="Running S Pay Agent base URL",
    )
    parser.add_argument(
        "--require-shadow-match",
        action="store_true",
        help="Fail when shadow mode returns a legacy reference that differs from the model",
    )
    parser.add_argument(
        "--require-confirmed",
        action="store_true",
        help="Require downstream_verification.status=CONFIRMED for this order",
    )
    parser.add_argument(
        "--expected-code",
        help="Fail unless the model returns this canonical diagnosis code",
    )
    args = parser.parse_args()

    readiness = request_json(args.base_url, "/ready", "GET", None)
    if readiness.get("status") != "ready":
        print(json.dumps({"ready": readiness}, ensure_ascii=False, indent=2))
        print("live E2E stopped: dependencies are not ready", file=sys.stderr)
        return 2

    result = request_json(args.base_url, "/diagnose", "POST", {"order_id": args.order_id})
    summary = {
        "order_id": args.order_id,
        "outcome": result.get("outcome"),
        "diagnosis_code": result.get("diagnosis_code"),
        "current_stage": result.get("current_stage"),
        "confidence": result.get("confidence"),
        "order_path": result.get("order_path", {}).get("state"),
        "downstream_verification": result.get("downstream_verification"),
        "shadow_comparison": result.get("shadow_comparison"),
        "missing_evidence": result.get("missing_evidence", []),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if result.get("diagnosis_code") in {"MODEL_UNAVAILABLE", "DATA_SOURCE_UNAVAILABLE"}:
        return 3
    if result.get("order_path", {}).get("state") != "complete":
        return 4
    verification = result.get("downstream_verification") or {}
    if args.require_confirmed and verification.get("status") != "CONFIRMED":
        return 6
    if args.expected_code and result.get("diagnosis_code") != args.expected_code:
        return 7
    comparison = result.get("shadow_comparison")
    if args.require_shadow_match and comparison and not comparison.get("matches_model"):
        return 5
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

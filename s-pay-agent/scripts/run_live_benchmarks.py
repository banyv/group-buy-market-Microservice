"""Run small, reproducible live benchmarks against the local development services.

The script deliberately uses only public business HTTP endpoints and the Agent's
read-only tool implementation. It creates test records with a unique prefix and
never issues SQL writes, refunds, closes orders, or publishes MQ messages.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from statistics import median
from typing import Any, Callable
from urllib.request import Request, urlopen

from s_pay_agent.core import Settings
from s_pay_agent.tools import LiveDiagnosticTools


GROUP_BUY_BASE_URL = "http://127.0.0.1:8091"
MALL_BASE_URL = "http://127.0.0.1:8080"
AGENT_BASE_URL = "http://127.0.0.1:8808"


@dataclass(frozen=True)
class Sample:
    elapsed_ms: float
    success: bool
    code: str | None


def request_json(url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body, headers=headers, method="POST" if body else "GET")
    with urlopen(request, timeout=120) as response:  # noqa: S310 - fixed local endpoints
        value = json.loads(response.read().decode("utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"{url} did not return a JSON object")
    return value


def timed(call: Callable[[], dict[str, Any]], success: Callable[[dict[str, Any]], bool]) -> Sample:
    started = time.perf_counter()
    try:
        response = call()
        return Sample(
            elapsed_ms=(time.perf_counter() - started) * 1000,
            success=success(response),
            code=str(response.get("code")) if response.get("code") is not None else None,
        )
    except Exception as exc:  # Keep a failed request in the real sample set.
        return Sample(elapsed_ms=(time.perf_counter() - started) * 1000, success=False, code=type(exc).__name__)


def percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * ratio + 0.999999)))
    return ordered[index]


def summary(samples: list[Sample], wall_seconds: float) -> dict[str, Any]:
    latencies = [item.elapsed_ms for item in samples]
    codes = Counter(item.code or "unknown" for item in samples)
    return {
        "samples": len(samples),
        "success_count": sum(item.success for item in samples),
        "success_rate": round(sum(item.success for item in samples) / len(samples), 4) if samples else 0.0,
        "wall_seconds": round(wall_seconds, 3),
        "qps": round(len(samples) / wall_seconds, 3) if wall_seconds else 0.0,
        "p50_ms": round(median(latencies), 2) if latencies else 0.0,
        "p95_ms": round(percentile(latencies, 0.95), 2),
        "p99_ms": round(percentile(latencies, 0.99), 2),
        "response_codes": dict(sorted(codes.items())),
    }


def market_config_payload(user_id: str) -> dict[str, Any]:
    return {"userId": user_id, "source": "s01", "channel": "c01", "goodsId": "9890001"}


def lock_payload(user_id: str, team_id: str, out_trade_no: str) -> dict[str, Any]:
    return {
        "userId": user_id,
        "teamId": team_id,
        "activityId": 100123,
        "goodsId": "9890001",
        "source": "s01",
        "channel": "c01",
        "outTradeNo": out_trade_no,
        "notifyConfigVO": {"notifyType": "MQ", "notifyMQ": "topic.team_success"},
    }


def benchmark_market_config(args: argparse.Namespace) -> dict[str, Any]:
    endpoint = f"{args.group_buy_base_url}/api/v1/gbm/index/query_group_buy_market_config"
    marker = f"{args.prefix}_config_{int(time.time() * 1000)}"
    payloads = [market_config_payload(f"{marker}_{index:03d}") for index in range(args.requests)]
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        samples = list(
            executor.map(
                lambda payload: timed(
                    lambda: request_json(endpoint, payload), lambda response: response.get("code") == "0000"
                ),
                payloads,
            )
        )
    return {"benchmark": "market_config_parallel_aggregation", **summary(samples, time.perf_counter() - started)}


def extract_out_trade_no(pay_form: Any) -> str:
    value = str(pay_form)
    match = re.search(r"out_trade_no(?:&quot;|\")\s*:\s*(?:&quot;|\")([A-Za-z0-9_-]+)", value)
    if not match:
        raise RuntimeError("cannot find out_trade_no in create_pay_order response")
    return match.group(1)


def create_payment(args: argparse.Namespace, user_id: str, team_id: str) -> str:
    response = request_json(
        f"{args.mall_base_url}/api/v1/alipay/create_pay_order",
        {"userId": user_id, "productId": "9890001", "teamId": team_id, "activityId": 100123, "marketType": 1},
    )
    if response.get("code") != "0000":
        raise RuntimeError(f"create_pay_order failed: {response.get('code')}")
    return extract_out_trade_no(response.get("data"))


async def query_team_state(out_trade_no: str) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    tools = LiveDiagnosticTools(Settings())
    try:
        items = await tools.query_group_buy_order_items(out_trade_no=out_trade_no)
        if not items:
            raise RuntimeError("leader payment record was not found by the read-only tool")
        team_id = items[0].team_id
        team = await tools.query_group_buy_order(team_id)
        all_items = await tools.query_group_buy_order_items(team_id=team_id)
        if team is None:
            raise RuntimeError("leader team was not found by the read-only tool")
        return team_id, team.model_dump(mode="json"), [item.model_dump(mode="json") for item in all_items]
    finally:
        await tools.close()


def benchmark_lock_contention(args: argparse.Namespace) -> dict[str, Any]:
    # pay_order.user_id is shorter than the general Agent identifier limit.
    # Keep this test identifier below that schema limit while retaining uniqueness.
    marker = f"b{int(time.time() * 1000) % 1_000_000_000}"
    leader_user = f"{marker}l"
    leader_trade_no = create_payment(args, leader_user, "")
    team_id, _, _ = asyncio.run(query_team_state(leader_trade_no))
    payment_endpoint = f"{args.mall_base_url}/api/v1/alipay/create_pay_order"
    participants = [f"{marker}{index:02d}" for index in range(args.requests)]

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        samples = list(
            executor.map(
                lambda user_id: timed(
                    lambda: request_json(
                        payment_endpoint,
                        {
                            "userId": user_id,
                            "productId": "9890001",
                            "teamId": team_id,
                            "activityId": 100123,
                            "marketType": 1,
                        },
                    ),
                    lambda response: response.get("code") == "0000",
                ),
                participants,
            )
        )
    _, team, items = asyncio.run(query_team_state(leader_trade_no))
    result = summary(samples, time.perf_counter() - started)
    result.update(
        {
            "benchmark": "redisson_stock_lock_contention",
            "team_id": team_id,
            "target_count": team["target_count"],
            "lock_count": team["lock_count"],
            "persisted_item_count": len(items),
            "no_oversell": team["lock_count"] <= team["target_count"] and len(items) <= team["target_count"],
        }
    )
    return result


def benchmark_agent(args: argparse.Namespace) -> dict[str, Any]:
    endpoint = f"{args.agent_base_url}/diagnose"
    samples: list[Sample] = []
    first_actions: list[str | None] = []
    diagnosis_codes: list[str | None] = []
    started = time.perf_counter()
    for _ in range(args.runs):
        started_one = time.perf_counter()
        try:
            response = request_json(endpoint, {"order_id": args.order_id, "message": "实时基准诊断"})
            samples.append(
                Sample(
                    elapsed_ms=(time.perf_counter() - started_one) * 1000,
                    success=response.get("outcome") == "DIAGNOSED",
                    code=str(response.get("diagnosis_code")),
                )
            )
            first_actions.append((response.get("execution_summary") or {}).get("first_plan_action"))
            diagnosis_codes.append(response.get("diagnosis_code"))
        except Exception as exc:
            samples.append(Sample((time.perf_counter() - started_one) * 1000, False, type(exc).__name__))
    result = summary(samples, time.perf_counter() - started)
    result.update(
        {
            "benchmark": "gpt_order_diagnosis",
            "order_id": args.order_id,
            "first_plan_actions": first_actions,
            "diagnosis_codes": diagnosis_codes,
        }
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", default="bench_20260713")
    parser.add_argument("--group-buy-base-url", default=GROUP_BUY_BASE_URL)
    parser.add_argument("--mall-base-url", default=MALL_BASE_URL)
    parser.add_argument("--agent-base-url", default=AGENT_BASE_URL)
    subparsers = parser.add_subparsers(dest="command", required=True)

    config = subparsers.add_parser("market-config")
    config.add_argument("--requests", type=int, default=20)
    config.add_argument("--concurrency", type=int, default=5)

    lock = subparsers.add_parser("lock-contention")
    lock.add_argument("--requests", type=int, default=12)
    lock.add_argument("--concurrency", type=int, default=12)

    agent = subparsers.add_parser("agent")
    agent.add_argument("--order-id", required=True)
    agent.add_argument("--runs", type=int, default=3)

    args = parser.parse_args()
    if args.command == "market-config":
        result = benchmark_market_config(args)
    elif args.command == "lock-contention":
        result = benchmark_lock_contention(args)
    else:
        result = benchmark_agent(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("success_count", 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())

import argparse
import json
import os
import sys
from typing import Any

import httpx


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manual smoke test helper for the stock movement API.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Base URL for the running API.")
    parser.add_argument(
        "--action",
        choices=["health", "analyze", "chat", "all"],
        default="all",
        help="Which smoke check to run.",
    )
    parser.add_argument("--ticker", default="AAPL", help="Ticker to analyze/chat about.")
    parser.add_argument("--start-date", default=None, help="Optional YYYY-MM-DD start date.")
    parser.add_argument("--end-date", default=None, help="Optional YYYY-MM-DD end date.")
    parser.add_argument("--threshold", type=float, default=2.0, help="Movement threshold.")
    parser.add_argument(
        "--direction",
        choices=["up", "down", "all"],
        default="all",
        help="Direction filter.",
    )
    parser.add_argument(
        "--question",
        default="Why did this stock move?",
        help="Question to ask the chat endpoint.",
    )
    return parser


def print_response(label: str, response: httpx.Response) -> None:
    print(f"\n=== {label} ===")
    print(f"status_code={response.status_code}")
    try:
        print(json.dumps(response.json(), indent=2))
    except ValueError:
        print(response.text)


def run_health(client: httpx.Client) -> int:
    response = client.get("/health")
    print_response("health", response)
    return 0 if response.is_success else 1


def run_analyze(client: httpx.Client, args: argparse.Namespace) -> int:
    params: dict[str, Any] = {
        "ticker": args.ticker,
        "threshold": args.threshold,
        "direction": args.direction,
    }
    if args.start_date:
        params["start_date"] = args.start_date
    if args.end_date:
        params["end_date"] = args.end_date

    response = client.get("/analyze", params=params)
    print_response("analyze", response)
    return 0 if response.is_success else 1


def run_chat(client: httpx.Client, args: argparse.Namespace) -> int:
    if not os.getenv("OPENAI_API_KEY"):
        print("\n=== chat ===")
        print("Skipping /chat because OPENAI_API_KEY is not set.")
        return 0

    payload: dict[str, Any] = {
        "ticker": args.ticker,
        "question": args.question,
        "threshold": args.threshold,
        "direction": args.direction,
    }
    if args.start_date:
        payload["start_date"] = args.start_date
    if args.end_date:
        payload["end_date"] = args.end_date

    response = client.post("/chat", json=payload)
    print_response("chat", response)
    return 0 if response.is_success else 1


def main() -> int:
    args = build_parser().parse_args()
    client = httpx.Client(base_url=args.base_url, timeout=30.0)
    try:
        exit_code = 0
        if args.action in {"health", "all"}:
            exit_code = max(exit_code, run_health(client))
        if args.action in {"analyze", "all"}:
            exit_code = max(exit_code, run_analyze(client, args))
        if args.action in {"chat", "all"}:
            exit_code = max(exit_code, run_chat(client, args))
        return exit_code
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())

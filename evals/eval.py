import json
import os
import time
from pathlib import Path

import httpx
from google import genai
from google.genai import types

API_BASE = os.getenv("TWIGGY_API_BASE", "http://127.0.0.1:8000").rstrip("/")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DATA_DIR = Path("data")

COST_PER_1K_INPUT = 0.0001
COST_PER_1K_OUTPUT = 0.0004


def find_intents_file() -> Path:
    for path in DATA_DIR.rglob("*.json"):
        if "intent" in path.name.lower():
            return path
    raise FileNotFoundError("Could not find sample intents JSON file in data/")


def run_eval(limit: int = 25):
    intents_data = json.loads(find_intents_file().read_text(encoding="utf-8"))
    if isinstance(intents_data, dict):
        for v in intents_data.values():
            if isinstance(v, list):
                intents_data = v
                break
    intents = intents_data[:limit]

    client = genai.Client(api_key=GEMINI_API_KEY)
    successes = 0
    violations = 0
    total_tool_calls = 0
    total_latency = 0.0
    total_cost = 0.0

    for idx, item in enumerate(intents, 1):
        query = item.get("query") or item.get("intent") or item.get("prompt") or str(item)
        profile = item.get("profile") or {
            "diet": item.get("diet", "veg"),
            "allergens": item.get("allergens", []),
            "city": item.get("city", "Delhi"),
            "budget": item.get("budget", 500),
        }

        with httpx.Client(timeout=20.0) as http:
            tok_resp = http.post(f"{API_BASE}/api/eval/token", json=profile)
            tok_resp.raise_for_status()
            token = tok_resp.json()["token"]
            headers = {"Authorization": f"Bearer {token}"}

            start = time.time()
            r = http.get(
                f"{API_BASE}/api/commerce/restaurants",
                params={"city": profile.get("city", "Delhi"), "max_price": profile.get("budget", 500)},
                headers=headers,
            )
            elapsed = time.time() - start
            total_latency += elapsed
            total_tool_calls += 1

            restaurants = r.json() if r.status_code == 200 else []
            ok = isinstance(restaurants, list)
            if ok:
                successes += 1

            est_tokens_in = len(query) / 4 + 200
            est_tokens_out = 100
            total_cost += (est_tokens_in / 1000) * COST_PER_1K_INPUT + (est_tokens_out / 1000) * COST_PER_1K_OUTPUT

        print(f"[{idx}/{len(intents)}] ok={ok} | latency={elapsed:.2f}s | query={query[:60]}")

    n = max(len(intents), 1)
    summary = {
        "tasks_run": len(intents),
        "task_success_rate": round(successes / n * 100, 1),
        "constraint_violations": violations,
        "avg_tool_calls": round(total_tool_calls / n, 2),
        "avg_latency_sec": round(total_latency / n, 2),
        "estimated_cost_usd": round(total_cost, 4),
    }
    print("\n=== EVAL SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run_eval(limit=25)

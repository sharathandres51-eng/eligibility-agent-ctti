"""
Entry point for the Benefits Eligibility Agent.
Runs the APScheduler-based proactive scan (Trigger B).
"""

import json
import os
import signal
import sys

from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv

from engine.schemes import get_active_schemes, get_scheme_by_name
from graph.workflow import run_agent_workflow, run_scheme_selector
from utils.langsmith_setup import setup_langsmith

load_dotenv()
setup_langsmith()

PROFILES_PATH = os.path.join(os.path.dirname(__file__), "data", "synthetic_profiles.json")


def load_citizen_profiles() -> list:
    """Load synthetic citizen profiles from JSON."""
    with open(PROFILES_PATH, "r") as f:
        return json.load(f)


def save_citizen_profiles(profiles: list):
    """Persist updated profiles (e.g. after marking as notified)."""
    with open(PROFILES_PATH, "w") as f:
        json.dump(profiles, f, indent=2, ensure_ascii=False)


def mark_as_notified(profiles: list, profile_id: str, scheme_name: str):
    """Mark a profile as notified for a given scheme."""
    from datetime import datetime, timezone

    for p in profiles:
        if p["id"] == profile_id:
            p.setdefault("already_notified", {})[scheme_name] = (
                datetime.now(timezone.utc).isoformat()
            )
            break


def run_eligibility_scan():
    """
    Trigger B: Scan all citizen profiles using agent-selected schemes.
    The agent reasons about which schemes to investigate per citizen,
    then the rule engine makes the deterministic eligibility call.
    """
    profiles = load_citizen_profiles()

    scanned = 0
    eligible = 0

    for profile in profiles:
        # Step 1: Agent selects which schemes to investigate
        selection_result = run_scheme_selector(profile)
        selected_schemes = selection_result["selected_schemes"]
        reasoning = selection_result["scheme_selection_reasoning"]

        print(f"  [{profile['id']}] Agent selected schemes: {selected_schemes}")
        print(f"  [{profile['id']}] Reasoning: {reasoning}")

        # Step 2: Run eligibility check only for selected schemes
        for scheme_name in selected_schemes:
            # Skip if already notified for this scheme
            if scheme_name in profile.get("already_notified", {}):
                continue

            try:
                scheme = get_scheme_by_name(scheme_name)
            except ValueError:
                print(f"  [{profile['id']}] Unknown scheme '{scheme_name}' — skipping")
                continue

            scanned += 1
            result = run_agent_workflow(profile, scheme)

            if result.get("eligibility_result"):
                eligible += 1

            if result.get("human_decision") == "pending":
                print(
                    f"  [PENDING REVIEW] {profile['id']} → {scheme_name} "
                    f"(eligible={result['eligibility_result']})"
                )

    print(f"Scan complete: {scanned} checks, {eligible} eligible found")


def main():
    demo_mode = os.getenv("DEMO_MODE", "true").lower() == "true"
    interval = 30 if demo_mode else 86400  # 30s demo, 24h production

    print(f"Starting Benefits Eligibility Agent ({'demo' if demo_mode else 'production'} mode)")
    print(f"Scan interval: {interval}s")
    print("Running initial scan...")
    run_eligibility_scan()

    scheduler = BlockingScheduler()
    scheduler.add_job(run_eligibility_scan, "interval", seconds=interval)

    # Graceful shutdown
    def shutdown(signum, frame):
        print("\nShutting down scheduler...")
        scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    print(f"Scheduler started — next scan in {interval}s")
    scheduler.start()


if __name__ == "__main__":
    main()
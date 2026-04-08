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

from engine.schemes import get_active_schemes
from graph.workflow import run_agent_workflow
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
    Trigger B: Scan all citizen profiles against all active schemes.
    Eligible profiles are queued for human review.
    """
    profiles = load_citizen_profiles()
    schemes = get_active_schemes()

    scanned = 0
    eligible = 0

    for profile in profiles:
        for scheme in schemes:
            # Skip if already notified for this scheme
            if scheme["name"] in profile.get("already_notified", {}):
                continue

            scanned += 1
            result = run_agent_workflow(profile, scheme)

            if result.get("eligibility_result"):
                eligible += 1

            # In non-UI mode, auto-approve for demo purposes
            if result.get("human_decision") == "pending":
                print(
                    f"  [PENDING REVIEW] {profile['id']} → {scheme['name']} "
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

"""
Streamlit UI for the Benefits Eligibility Agent.
Four tabs: Live Dashboard, Human Review Queue, Audit Log, Simulate New Scheme.

NOTE: Production deployment requires Catalan-first output (AINA model).
English used here for POC testing and demo purposes only.
"""

import csv
import io
import json
import os
from datetime import datetime, timezone

import streamlit as st

from engine.rule_engine import evaluate_eligibility
from engine.schemes import SCHEMES, get_active_schemes, get_scheme_by_name
from graph.workflow import run_agent_workflow, run_scheme_selector
from utils.langsmith_setup import setup_langsmith

setup_langsmith()

# --- Paths ---
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
PROFILES_PATH = os.path.join(DATA_DIR, "synthetic_profiles.json")
AUDIT_LOG_PATH = os.path.join(DATA_DIR, "audit_log.json")


# --- Data helpers ---
def load_profiles() -> list:
    with open(PROFILES_PATH, "r") as f:
        return json.load(f)


def save_profiles(profiles: list):
    with open(PROFILES_PATH, "w") as f:
        json.dump(profiles, f, indent=2, ensure_ascii=False)


def load_audit_log() -> list:
    if not os.path.exists(AUDIT_LOG_PATH):
        return []
    with open(AUDIT_LOG_PATH, "r") as f:
        return json.load(f)


def save_audit_log(log: list):
    with open(AUDIT_LOG_PATH, "w") as f:
        json.dump(log, f, indent=2, ensure_ascii=False)


# --- Session state init ---
if "review_queue" not in st.session_state:
    st.session_state.review_queue = []
if "scan_results" not in st.session_state:
    st.session_state.scan_results = []
if "scheduler_running" not in st.session_state:
    st.session_state.scheduler_running = False
if "last_scan_time" not in st.session_state:
    st.session_state.last_scan_time = None
if "scan_count" not in st.session_state:
    st.session_state.scan_count = 0
if "total_eligible" not in st.session_state:
    st.session_state.total_eligible = 0
if "total_scanned" not in st.session_state:
    st.session_state.total_scanned = 0
if "scheduler" not in st.session_state:
    st.session_state.scheduler = None
if "scheme_selections" not in st.session_state:
    st.session_state.scheme_selections = []


def run_scan(schemes=None):
    """Run eligibility scan across all profiles and specified schemes."""
    profiles = load_profiles()
    use_selector = schemes is None  # Use agent scheme selection for regular scans

    if schemes is None:
        schemes = get_active_schemes()

    results = []
    for profile in profiles:
        # Step 1: If regular scan, let the agent select schemes
        if use_selector:
            selection_result = run_scheme_selector(profile)
            selected_scheme_names = selection_result["selected_schemes"]
            reasoning = selection_result["scheme_selection_reasoning"]

            st.session_state.scheme_selections.append({
                "profile_id": profile["id"],
                "name": profile["name"],
                "selected_schemes": selected_scheme_names,
                "reasoning": reasoning,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

            # Filter schemes to only those selected by the agent
            profile_schemes = [
                s for s in schemes if s["name"] in selected_scheme_names
            ]
        else:
            profile_schemes = schemes

        for scheme in profile_schemes:
            if scheme["name"] in profile.get("already_notified", {}):
                continue

            result = run_agent_workflow(profile, scheme)
            entry = {
                "profile_id": profile["id"],
                "name": profile["name"],
                "scheme": scheme["name"],
                "eligible": result.get("eligibility_result", False),
                "reason": result.get("eligibility_reason", ""),
                "is_borderline": result.get("is_borderline", False),
                "notification": result.get("draft_notification", ""),
                "caseworker_explanation": result.get("caseworker_explanation", ""),
                "human_decision": result.get("human_decision", "pending"),
                "confidence": result.get("confidence", 0.0),
                "fields_accessed": result.get("fields_accessed", []),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            results.append(entry)

            if entry["eligible"] and entry["notification"]:
                st.session_state.review_queue.append(entry)

    st.session_state.scan_results.extend(results)
    st.session_state.last_scan_time = datetime.now(timezone.utc).isoformat()
    st.session_state.scan_count += 1
    st.session_state.total_scanned += len(results)
    st.session_state.total_eligible += sum(1 for r in results if r["eligible"])

    return results


# --- Page config ---
st.set_page_config(
    page_title="Eligibility Agent — Government of Catalonia",
    page_icon="🏛️",
    layout="wide",
)

st.title("🏛️ Social Benefits Eligibility Agent")
st.caption("Government of Catalonia — Proof of Concept")

tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Live Dashboard",
    "👤 Human Review Queue",
    "📋 Audit Log",
    "🆕 Simulate New Scheme",
])

# === TAB 1: Live Dashboard ===
with tab1:
    st.header("Live Dashboard")

    col1, col2 = st.columns(2)
    with col1:
        if st.button("▶️ Run Scan Now", type="primary"):
            with st.spinner("Scanning profiles..."):
                results = run_scan()
            st.success(f"Scan complete: {len(results)} checks performed")
            st.rerun()

    with col2:
        if st.button("🗑️ Reset Data"):
            st.session_state.review_queue = []
            st.session_state.scan_results = []
            st.session_state.scheme_selections = []
            st.session_state.total_scanned = 0
            st.session_state.total_eligible = 0
            st.session_state.scan_count = 0
            st.session_state.last_scan_time = None
            save_audit_log([])
            profiles = load_profiles()
            for p in profiles:
                p["already_notified"] = {}
            save_profiles(profiles)
            st.success("Data reset")
            st.rerun()

    # Stats
    st.divider()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Scans completed", st.session_state.scan_count)
    c2.metric("Profiles checked", st.session_state.total_scanned)
    c3.metric("Eligible found", st.session_state.total_eligible)
    c4.metric("Pending review", len(st.session_state.review_queue))

    if st.session_state.last_scan_time:
        st.info(f"Last scan: {st.session_state.last_scan_time}")

    # Scheme selection reasoning
    if st.session_state.scheme_selections:
        st.subheader("Agent Scheme Selection Reasoning")
        for sel in reversed(st.session_state.scheme_selections[-15:]):
            with st.container():
                st.markdown(
                    f"**[{sel['profile_id']}] {sel['name']}**"
                )
                st.markdown(
                    f"→ Agent selected schemes to check: "
                    f"**{', '.join(sel['selected_schemes'])}**"
                )
                st.markdown(f"→ Reasoning: *\"{sel['reasoning']}\"*")

                # Find matching scan results for this profile
                matching = [
                    r for r in st.session_state.scan_results
                    if r["profile_id"] == sel["profile_id"]
                ]
                for r in matching:
                    status = "ELIGIBLE" if r["eligible"] else "NOT ELIGIBLE"
                    st.markdown(
                        f"→ Rule engine: **{status}** for {r['scheme']}"
                    )
                    if r["eligible"] and r.get("notification"):
                        st.markdown(
                            "→ Notification drafted — awaiting caseworker review"
                        )
                st.divider()

    # Recent results
    if st.session_state.scan_results:
        st.subheader("Recent Results")
        for r in reversed(st.session_state.scan_results[-20:]):
            status = "✅ Eligible" if r["eligible"] else "❌ Not eligible"
            border = " ⚠️ BORDERLINE" if r.get("is_borderline") else ""
            st.text(
                f"{r['profile_id']} | {r['name']:20s} | {r['scheme']:16s} | {status}{border}"
            )


# === TAB 2: Human Review Queue ===
with tab2:
    st.header("Human Review Queue")

    if not st.session_state.review_queue:
        st.info("No notifications pending review. Run a scan first.")
    else:
        for i, item in enumerate(st.session_state.review_queue):
            with st.expander(
                f"{'⚠️ ' if item.get('is_borderline') else ''}"
                f"{item['profile_id']} — {item['name']} → {item['scheme']} "
                f"({'BORDERLINE' if item.get('is_borderline') else 'ELIGIBLE'})",
                expanded=True,
            ):
                st.markdown(f"**Citizen:** {item['name']} | **Scheme:** {item['scheme']}")
                st.divider()

                # Caseworker explanation — shown first
                if item.get("caseworker_explanation"):
                    st.markdown("**CASEWORKER EXPLANATION:**")
                    st.markdown(item["caseworker_explanation"])
                    st.markdown("")

                # Draft notification
                if item.get("notification"):
                    st.markdown("**DRAFT CITIZEN NOTIFICATION:**")
                    st.markdown(item["notification"])

                st.markdown("")
                st.markdown(
                    f"**Fields accessed:** {', '.join(item.get('fields_accessed', []))}"
                )
                st.markdown(f"**Confidence:** {item['confidence']:.0%}")

                col_a, col_r = st.columns(2)
                with col_a:
                    if st.button(
                        "✅ Approve",
                        key=f"approve_{i}",
                        type="primary",
                    ):
                        item["human_decision"] = "approved"
                        log = load_audit_log()
                        for entry in log:
                            if (
                                entry["profile_id"] == item["profile_id"]
                                and entry["scheme"] == item["scheme"]
                                and entry["human_decision"] in (None, "pending")
                            ):
                                entry["human_decision"] = "approved"
                                entry["regulatory_note"] = (
                                    "EU AI Act Article 22 — human review completed"
                                )
                                break
                        save_audit_log(log)
                        profiles = load_profiles()
                        for p in profiles:
                            if p["id"] == item["profile_id"]:
                                p.setdefault("already_notified", {})[item["scheme"]] = (
                                    datetime.now(timezone.utc).isoformat()
                                )
                                break
                        save_profiles(profiles)
                        st.session_state.review_queue.pop(i)
                        st.success(f"Notification approved for {item['name']}")
                        st.rerun()

                with col_r:
                    if st.button("❌ Reject", key=f"reject_{i}"):
                        item["human_decision"] = "rejected"
                        log = load_audit_log()
                        for entry in log:
                            if (
                                entry["profile_id"] == item["profile_id"]
                                and entry["scheme"] == item["scheme"]
                                and entry["human_decision"] in (None, "pending")
                            ):
                                entry["human_decision"] = "rejected"
                                entry["regulatory_note"] = (
                                    "EU AI Act Article 22 — human review completed"
                                )
                                break
                        save_audit_log(log)
                        st.session_state.review_queue.pop(i)
                        st.warning(f"Notification rejected for {item['name']}")
                        st.rerun()


# === TAB 3: Audit Log ===
with tab3:
    st.header("Audit Log")

    log = load_audit_log()
    if not log:
        st.info("Audit log is empty. Run a scan first.")
    else:
        st.metric("Total entries", len(log))

        display_data = []
        for entry in log:
            display_data.append({
                "Profile ID": entry.get("profile_id", ""),
                "Scheme": entry.get("scheme", ""),
                "Fields Accessed": ", ".join(entry.get("fields_accessed", [])),
                "Eligible": "Yes" if entry.get("eligibility_result") else "No",
                "Borderline": "Yes" if entry.get("is_borderline") else "No",
                "Explanation": entry.get("caseworker_explanation", "")[:80] + "..."
                if len(entry.get("caseworker_explanation", "")) > 80
                else entry.get("caseworker_explanation", ""),
                "Notification": "Yes" if entry.get("notification_generated") else "No",
                "Human Decision": entry.get("human_decision", "—"),
                "Timestamp": entry.get("timestamp", ""),
                "Regulatory Note": entry.get("regulatory_note", ""),
            })

        st.dataframe(display_data, use_container_width=True)

        csv_buffer = io.StringIO()
        if display_data:
            writer = csv.DictWriter(csv_buffer, fieldnames=display_data[0].keys())
            writer.writeheader()
            writer.writerows(display_data)

        st.download_button(
            "📥 Export to CSV",
            data=csv_buffer.getvalue(),
            file_name=f"audit_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
        )


# === TAB 4: Simulate New Scheme (Trigger A) ===
with tab4:
    st.header("Simulate New Scheme (Trigger A)")
    st.caption(
        "Create a new benefit scheme and run an immediate population scan "
        "— demonstrating Trigger A."
    )

    with st.form("new_scheme_form"):
        scheme_name = st.text_input("Scheme name", value="Housing Aid")
        display_name = st.text_input("Full name", value="Housing Rental Assistance")
        income_threshold = st.number_input(
            "Monthly income threshold (€)", value=800.00, min_value=0.0, step=50.0
        )
        min_residency = st.number_input(
            "Minimum residency years", value=1, min_value=0, step=1
        )
        min_age = st.number_input("Minimum age", value=18, min_value=0, step=1)
        max_age = st.number_input("Maximum age", value=65, min_value=0, step=1)

        submitted = st.form_submit_button("🚀 Launch New Scheme", type="primary")

    if submitted:
        new_scheme = {
            "name": scheme_name,
            "display_name": display_name,
            "description": f"{display_name} programme",
            "base_income_threshold": income_threshold,
            "additional_member_amount": 0,
            "income_period": "monthly",
            "min_residency_years": min_residency,
            "min_age": min_age,
            "max_age": max_age,
            "valid_employment_statuses": [
                "seeking_work",
                "unable_to_work",
                "employed",
            ],
            "borderline_pct": 0.05,
            "required_fields": [
                "monthly_income",
                "household_size",
                "employment_status",
                "residency_years",
                "age",
            ],
        }

        with st.spinner("Scanning entire population with new scheme..."):
            results = run_scan(schemes=[new_scheme])

        eligible_count = sum(1 for r in results if r["eligible"])
        st.success(
            f"Scan complete: {len(results)} profiles checked, "
            f"{eligible_count} eligible found. "
            f"Check the Human Review Queue."
        )
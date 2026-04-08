"""
Streamlit UI for the Benefits Eligibility Agent.
Four tabs: Live Dashboard, Human Review Queue, Audit Log, Simulate New Scheme.
"""

import json
import os
import threading
import time
from datetime import datetime, timezone

import streamlit as st
from apscheduler.schedulers.background import BackgroundScheduler

from engine.rule_engine import evaluate_eligibility
from engine.schemes import SCHEMES, get_active_schemes, get_scheme_by_name
from graph.workflow import run_agent_workflow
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


def run_scan(schemes=None):
    """Run eligibility scan across all profiles and specified schemes."""
    profiles = load_profiles()
    if schemes is None:
        schemes = get_active_schemes()

    results = []
    for profile in profiles:
        for scheme in schemes:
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
                "human_decision": result.get("human_decision", "pending"),
                "confidence": result.get("confidence", 0.0),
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
    page_title="Agent d'Elegibilitat — Generalitat de Catalunya",
    page_icon="🏛️",
    layout="wide",
)

st.title("🏛️ Agent d'Elegibilitat de Beneficis Socials")
st.caption("Generalitat de Catalunya — Prova de Concepte")

tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Tauler en Viu",
    "👤 Cua de Revisió Humana",
    "📋 Registre d'Auditoria",
    "🆕 Simular Nou Esquema",
])

# === TAB 1: Live Dashboard ===
with tab1:
    st.header("Tauler en Viu")

    col1, col2 = st.columns(2)
    with col1:
        if st.button("▶️ Executar Escaneig Ara", type="primary"):
            with st.spinner("Escanejant perfils..."):
                results = run_scan()
            st.success(f"Escaneig completat: {len(results)} comprovacions")
            st.rerun()

    with col2:
        if st.button("🗑️ Reiniciar Dades"):
            st.session_state.review_queue = []
            st.session_state.scan_results = []
            st.session_state.total_scanned = 0
            st.session_state.total_eligible = 0
            st.session_state.scan_count = 0
            st.session_state.last_scan_time = None
            # Reset audit log
            save_audit_log([])
            # Reset already_notified
            profiles = load_profiles()
            for p in profiles:
                p["already_notified"] = {}
            save_profiles(profiles)
            st.success("Dades reiniciades")
            st.rerun()

    # Stats
    st.divider()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Escaneigs realitzats", st.session_state.scan_count)
    c2.metric("Perfils comprovats", st.session_state.total_scanned)
    c3.metric("Elegibles trobats", st.session_state.total_eligible)
    c4.metric("Pendents de revisió", len(st.session_state.review_queue))

    if st.session_state.last_scan_time:
        st.info(f"Últim escaneig: {st.session_state.last_scan_time}")

    # Recent results
    if st.session_state.scan_results:
        st.subheader("Resultats recents")
        for r in reversed(st.session_state.scan_results[-20:]):
            status = "✅ Elegible" if r["eligible"] else "❌ No elegible"
            border = " ⚠️ LÍMIT" if r.get("is_borderline") else ""
            st.text(
                f"{r['profile_id']} | {r['name']:20s} | {r['scheme']:16s} | {status}{border}"
            )


# === TAB 2: Human Review Queue ===
with tab2:
    st.header("Cua de Revisió Humana")

    if not st.session_state.review_queue:
        st.info("No hi ha notificacions pendents de revisió. Executeu un escaneig primer.")
    else:
        for i, item in enumerate(st.session_state.review_queue):
            with st.expander(
                f"{'⚠️ ' if item.get('is_borderline') else ''}"
                f"{item['profile_id']} — {item['name']} → {item['scheme']} "
                f"({'LÍMIT' if item.get('is_borderline') else 'ELEGIBLE'})",
                expanded=True,
            ):
                st.markdown(f"**Esquema:** {item['scheme']}")
                st.markdown(f"**Motiu:** {item['reason']}")
                st.markdown(f"**Confiança:** {item['confidence']:.0%}")

                if item.get("notification"):
                    st.markdown("---")
                    st.markdown("**Esborrany de notificació:**")
                    st.markdown(item["notification"])

                col_a, col_r = st.columns(2)
                with col_a:
                    if st.button(
                        "✅ Aprovar",
                        key=f"approve_{i}",
                        type="primary",
                    ):
                        item["human_decision"] = "approved"
                        # Update audit log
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
                        # Mark as notified
                        profiles = load_profiles()
                        for p in profiles:
                            if p["id"] == item["profile_id"]:
                                p.setdefault("already_notified", {})[item["scheme"]] = (
                                    datetime.now(timezone.utc).isoformat()
                                )
                                break
                        save_profiles(profiles)
                        st.session_state.review_queue.pop(i)
                        st.success(f"Notificació aprovada per a {item['name']}")
                        st.rerun()

                with col_r:
                    if st.button("❌ Rebutjar", key=f"reject_{i}"):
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
                        st.warning(f"Notificació rebutjada per a {item['name']}")
                        st.rerun()


# === TAB 3: Audit Log ===
with tab3:
    st.header("Registre d'Auditoria")

    log = load_audit_log()
    if not log:
        st.info("El registre d'auditoria és buit. Executeu un escaneig primer.")
    else:
        # Summary
        st.metric("Total d'entrades", len(log))

        # Table
        display_data = []
        for entry in log:
            display_data.append({
                "ID Perfil": entry.get("profile_id", ""),
                "Esquema": entry.get("scheme", ""),
                "Camps Accedits": ", ".join(entry.get("fields_accessed", [])),
                "Elegible": "Sí" if entry.get("eligibility_result") else "No",
                "Límit": "Sí" if entry.get("is_borderline") else "No",
                "Notificació": "Sí" if entry.get("notification_generated") else "No",
                "Decisió Humana": entry.get("human_decision", "—"),
                "Timestamp": entry.get("timestamp", ""),
                "Nota Regulatòria": entry.get("regulatory_note", ""),
            })

        st.dataframe(display_data, use_container_width=True)

        # CSV export
        import csv
        import io

        csv_buffer = io.StringIO()
        if display_data:
            writer = csv.DictWriter(csv_buffer, fieldnames=display_data[0].keys())
            writer.writeheader()
            writer.writerows(display_data)

        st.download_button(
            "📥 Exportar a CSV",
            data=csv_buffer.getvalue(),
            file_name=f"audit_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
        )


# === TAB 4: Simulate New Scheme (Trigger A) ===
with tab4:
    st.header("Simular Nou Esquema (Trigger A)")
    st.caption(
        "Creeu un nou esquema de beneficis i executeu un escaneig immediat "
        "de tota la població — demostrant el Trigger A."
    )

    with st.form("new_scheme_form"):
        scheme_name = st.text_input("Nom de l'esquema", value="Ajut Habitatge")
        display_name = st.text_input("Nom complet", value="Ajut al Lloguer d'Habitatge")
        income_threshold = st.number_input(
            "Llindar d'ingressos mensuals (€)", value=800.00, min_value=0.0, step=50.0
        )
        min_residency = st.number_input(
            "Anys mínims de residència", value=1, min_value=0, step=1
        )
        min_age = st.number_input("Edat mínima", value=18, min_value=0, step=1)
        max_age = st.number_input("Edat màxima", value=65, min_value=0, step=1)

        submitted = st.form_submit_button("🚀 Llançar Nou Esquema", type="primary")

    if submitted:
        new_scheme = {
            "name": scheme_name,
            "display_name": display_name,
            "description": f"Programa de {display_name.lower()}",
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

        with st.spinner("Escanejant tota la població amb el nou esquema..."):
            results = run_scan(schemes=[new_scheme])

        eligible_count = sum(1 for r in results if r["eligible"])
        st.success(
            f"Escaneig completat: {len(results)} perfils comprovats, "
            f"{eligible_count} elegibles trobats. "
            f"Consulteu la Cua de Revisió Humana."
        )

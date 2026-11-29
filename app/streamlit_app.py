"""Demo UI. Thin on purpose: it only calls the pipeline and renders its report (ADR-010)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # `streamlit run app/streamlit_app.py` does not put the project root on the path
    sys.path.insert(0, str(ROOT))

from pa_review.config import Settings  # noqa: E402
from pa_review.errors import PAReviewError  # noqa: E402
from pa_review.ingestion import load_files, load_folder  # noqa: E402
from pa_review.pipeline import build_pipeline  # noqa: E402
from pa_review.report import to_required_json  # noqa: E402

SAMPLE_CASE = ROOT / "data" / "case_PA-2025-847291"
STATUS_ICON = {"PASS": "✅", "FAIL": "❌", "UNKNOWN": "❔"}
STATUS_COLOR = {"PASS": "green", "FAIL": "red", "UNKNOWN": "orange"}
SEVERITY_COLOR = {"material": "red", "minor": "orange", "info": "gray"}
STEPS = (
    ("1 · Ingest", "Read the PDFs and recognise each document type."),
    ("2 · Extract", "Pull facts per document, each with a verifiable quote."),
    ("3 · Check", "Consolidate sources and flag inconsistencies."),
    ("4 · Decide", "Fixed rules evaluate the four approval criteria."),
    ("5 · Explain", "Write a short, traceable reason for the decision."),
)
FOOTER = "Built by Lior Trachtman · Harel AI Engineer home assignment"
SEVERITY_ORDER = ("material", "minor", "info")
SEVERITY_TITLE = {
    "material": "Material (block approval)",
    "minor": "Minor (reported to the reviewer)",
    "info": "Info",
}


def _run(documents, mode: str, on_progress: Callable[[str], None] | None = None) -> dict:
    report = build_pipeline(Settings.from_env(), mode).run(documents, on_progress)
    return to_required_json(report)


def _run_uploads(files, mode: str, on_progress: Callable[[str], None] | None = None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for f in files:
            path = Path(tmp) / Path(f.name).name
            path.write_bytes(f.getvalue())
            paths.append(path)
        return _run(load_files(paths), mode, on_progress)


def _dash(value: object, suffix: str = "") -> str:
    return "-" if value is None else f"{value}{suffix}"


def _header() -> None:
    st.title("Prior Authorization AI Review")
    st.markdown("**Robotic-assisted transbronchial lung biopsy** - AI-assisted pre-approval review")
    st.caption("LLM extracts and explains · deterministic rules decide · every value is traceable")
    with st.expander("How it works"):
        for col, (title, text) in zip(st.columns(len(STEPS)), STEPS, strict=True):
            col.markdown(f"**{title}**")
            col.caption(text)


def _banner(recommendation: dict) -> None:
    if recommendation["status"] == "APPROVE":
        st.success("## ✅ APPROVE")
    else:
        st.warning("## ⚠️ MANUAL REVIEW")
    st.write(recommendation["reason"])


def _metrics(summary: dict) -> None:
    items = [
        ("Nodule size", _dash(summary["nodule_size"])),
        ("Lung-RADS", _dash(summary["lung_rads"])),
        ("SUVmax", _dash(summary["suv_max"])),
        ("FEV1", _dash(summary["fev1_percent"], "%")),
        ("DLCO", _dash(summary["dlco_percent"], "%")),
        ("Coagulation", _dash(summary["coagulation_status"])),
    ]
    for col, (label, value) in zip(st.columns(len(items)), items, strict=True):
        col.metric(label, value)


def _criteria_cards(criteria: list[dict]) -> None:
    st.subheader("Approval criteria")
    for col, c in zip(st.columns(max(len(criteria), 1)), criteria, strict=False):
        with col, st.container(border=True):
            st.markdown(f"{STATUS_ICON.get(c['status'], '❔')} **{c['id'].replace('_', ' ').title()}**")
            st.markdown(f":{STATUS_COLOR.get(c['status'], 'gray')}-badge[{c['status']}]")
            st.caption(c["detail"])


def _flags(audit: dict) -> None:
    st.subheader("Flags")
    flags = audit.get("flags", [])
    if not flags:
        st.caption("No flags.")
    for severity in SEVERITY_ORDER:
        for f in (f for f in flags if f["severity"] == severity):
            st.markdown(f":{SEVERITY_COLOR[severity]}-badge[{severity.upper()}] `{f['code']}` {f['message']}")
    if audit.get("blocking_reasons"):
        st.error("Blocking: " + "; ".join(audit["blocking_reasons"]))


def _show_result(result: dict) -> None:
    audit = result.get("audit", {})
    _banner(result["recommendation"])
    _metrics(result["clinical_summary"])
    _criteria_cards(audit.get("criteria", []))
    _flags(audit)

    summary_tab, evidence_tab, run_tab, json_tab = st.tabs(["Summary", "Evidence", "Run details", "JSON"])
    with summary_tab:
        rows = {
            "case_id": result["case_id"],
            **{f"patient.{k}": v for k, v in result["patient"].items()},
            **{f"request.{k}": v for k, v in result["request"].items()},
            **{f"summary.{k}": v for k, v in result["clinical_summary"].items()},
        }
        st.table({"Field": list(rows), "Value": ["-" if v is None else str(v) for v in rows.values()]})
    with evidence_tab:
        evidence = [
            {"field": field, "source": o["source"], "value": str(o["value"]), "quote": o["quote"] or ""}
            for field, observations in audit.get("evidence", {}).items()
            for o in observations
        ]
        st.dataframe(evidence, width="stretch")
    with run_tab:
        st.json({k: audit.get(k) for k in ("extraction_mode", "explainer", "model", "fallbacks", "documents")})
    with json_tab:
        text = json.dumps(result, indent=2, ensure_ascii=False)
        st.download_button("Download JSON", data=text, file_name="output.json", mime="application/json")
        st.code(text, language="json")


def _sidebar(settings: Settings) -> str:
    with st.sidebar:
        st.header("Settings")
        mode = st.selectbox("Mode", ["auto", "rules", "llm"], help="auto = LLM if an API key is configured, else rules")
        st.write("API key: " + ("✅ configured" if settings.llm_enabled else "❌ not set (offline rules mode)"))
        st.caption(f"Model: {settings.model}")
        st.info(
            "**About**  \nReads the case documents, extracts the facts, checks them against the approval criteria "
            "and recommends APPROVE or MANUAL_REVIEW. Demo on synthetic data - not clinical advice."
        )
    return mode


def main() -> None:
    st.set_page_config(page_title="Prior Authorization AI Review", page_icon="🩺", layout="wide")
    _header()
    mode = _sidebar(Settings.from_env())

    busy = "pending" in st.session_state  # a review is running: keep both buttons disabled
    files = st.file_uploader("Upload the case PDFs", type="pdf", accept_multiple_files=True, disabled=busy)
    col_sample, col_upload = st.columns(2)
    col_sample.button("Use sample case", on_click=_start, args=("sample",), disabled=busy)
    col_upload.button("Review uploaded files", on_click=_start, args=("upload",), disabled=busy or not files)

    if busy:
        _review(st.session_state["pending"], files, mode)
        del st.session_state["pending"]
        st.rerun()  # redraw with the buttons enabled again

    if "error" in st.session_state:
        st.error(f"Review failed: {st.session_state['error']}")
    if "result" in st.session_state:
        with st.status(st.session_state["review_label"], state="complete", expanded=False):
            for message in st.session_state["review_log"]:
                st.write(message)
        _show_result(st.session_state["result"])
    st.divider()
    st.caption(FOOTER)


def _start(kind: str) -> None:
    st.session_state["pending"] = kind


def _review(kind: str, files, mode: str) -> None:
    """Run the pipeline inside a live status box and store the outcome in session state."""
    for key in ("result", "error"):
        st.session_state.pop(key, None)
    log: list[str] = []
    started = time.monotonic()
    with st.status("Reviewing case...", expanded=True) as status:

        def progress(message: str) -> None:
            log.append(message)
            status.write(message)

        try:
            result = (
                _run(load_folder(SAMPLE_CASE), mode, progress)
                if kind == "sample"
                else _run_uploads(files, mode, progress)
            )
        except PAReviewError as exc:
            st.session_state["error"] = str(exc)
            status.update(label="Review failed", state="error", expanded=True)
        else:
            label = f"{result['recommendation']['status']} - completed in {time.monotonic() - started:.1f} s"
            st.session_state.update(result=result, review_log=log, review_label=label)
            status.update(label=label, state="complete", expanded=False)


if __name__ == "__main__":  # streamlit runs the script as __main__; imports (tests) stay side-effect free
    main()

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


def _show_result(result: dict) -> None:
    recommendation = result["recommendation"]
    audit = result.get("audit", {})
    if recommendation["status"] == "APPROVE":
        st.success("APPROVE", icon="✅")
    else:
        st.warning("MANUAL_REVIEW", icon="⚠️")
    st.write(recommendation["reason"])

    st.subheader("Clinical summary")
    summary = {"case_id": result["case_id"], **result["clinical_summary"]}
    st.table({"Field": list(summary), "Value": ["-" if v is None else str(v) for v in summary.values()]})

    st.subheader("Approval criteria")
    for c in audit.get("criteria", []):
        st.markdown(f"{STATUS_ICON.get(c['status'], '❔')} **{c['id']}** - {c['detail']}")
    if audit.get("blocking_reasons"):
        st.error("Blocking: " + "; ".join(audit["blocking_reasons"]))

    st.subheader("Flags")
    flags = audit.get("flags", [])
    if not flags:
        st.caption("No flags.")
    for severity in SEVERITY_ORDER:
        group = [f for f in flags if f["severity"] == severity]
        if group:
            st.markdown(f"**{SEVERITY_TITLE[severity]}**")
            for f in group:
                st.markdown(f"- `{f['code']}` {f['message']}")

    with st.expander("Evidence (value, source document, quote)"):
        rows = [
            {"field": field, "source": o["source"], "value": str(o["value"]), "quote": o["quote"] or ""}
            for field, observations in audit.get("evidence", {}).items()
            for o in observations
        ]
        st.dataframe(rows, width="stretch")
    with st.expander("Run details"):
        st.json({k: audit.get(k) for k in ("extraction_mode", "explainer", "model", "fallbacks", "documents")})

    st.download_button(
        "Download JSON",
        data=json.dumps(result, indent=2, ensure_ascii=False),
        file_name="output.json",
        mime="application/json",
    )


def main() -> None:
    st.set_page_config(page_title="Prior Authorization Review", page_icon="🩺", layout="wide")
    st.title("Prior Authorization AI Review")
    st.caption(
        "The LLM extracts and explains; deterministic rules decide. Missing or uncertain data goes to manual review."
    )

    settings = Settings.from_env()
    with st.sidebar:
        st.header("Settings")
        mode = st.selectbox("Mode", ["auto", "rules", "llm"], help="auto = LLM if an API key is configured, else rules")
        st.write("API key: " + ("✅ configured" if settings.llm_enabled else "❌ not set (offline rules mode)"))
        st.caption(f"Model: {settings.model}")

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

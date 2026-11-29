"""Demo UI. Thin on purpose: it only calls the pipeline and renders its report (ADR-010)."""

from __future__ import annotations

import json
import sys
import tempfile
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


def _run(documents, mode: str) -> dict:
    report = build_pipeline(Settings.from_env(), mode).run(documents)  # type: ignore[arg-type]
    return to_required_json(report)


def _run_uploads(files, mode: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for f in files:
            path = Path(tmp) / Path(f.name).name
            path.write_bytes(f.getvalue())
            paths.append(path)
        return _run(load_files(paths), mode)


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

    files = st.file_uploader("Upload the case PDFs", type="pdf", accept_multiple_files=True)
    col_sample, col_upload = st.columns(2)
    use_sample = col_sample.button("Use sample case")
    run_upload = col_upload.button("Review uploaded files", disabled=not files)

    try:
        if use_sample:
            st.session_state["result"] = _run(load_folder(SAMPLE_CASE), mode)
        elif run_upload:
            st.session_state["result"] = _run_uploads(files, mode)
    except PAReviewError as exc:
        st.session_state.pop("result", None)
        st.error(f"Review failed: {exc}")

    if "result" in st.session_state:
        _show_result(st.session_state["result"])


if __name__ == "__main__":  # streamlit runs the script as __main__; imports (tests) stay side-effect free
    main()

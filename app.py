"""Streamlit dashboard for the Topic 12 tool-response assessment."""

from __future__ import annotations

import io
import json
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Callable

import streamlit as st

from ablation import run_ablation
from main import run_guardrails, run_task1, run_task2, run_task3, run_task4, run_task5

ROOT = Path(__file__).resolve().parent
TRACE_DIR = ROOT / "traces"

TASKS: list[tuple[str, str, Callable[[], dict[str, Any]], str]] = [
    ("Task 1", "Response envelope", run_task1, "Typed {ok, data, error, meta} responses for success and failure."),
    ("Task 2", "Budgeted observations", run_task2, "Tokenizer-aware truncation and explicit budget rejection."),
    ("Task 3", "Error taxonomy", run_task3, "Retryable, user-fixable and fatal errors with distinct actions."),
    ("Task 4", "Run-local cache", run_task4, "Identical calls reuse a cached observation and emit a cache-hit log."),
    ("Task 5", "Ablation study", run_task5, "Compare raw and shaped observations on ten deterministic goals."),
]


def _execute(label: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    output = io.StringIO()
    with redirect_stdout(output):
        result = fn()
    st.session_state[f"result_{label}"] = result
    st.session_state[f"output_{label}"] = output.getvalue()
    return result


def _trace_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        if TRACE_DIR.exists():
            for path in sorted(TRACE_DIR.glob("*")):
                if path.is_file():
                    archive.write(path, arcname=f"traces/{path.name}")
    return buffer.getvalue()


st.set_page_config(page_title="Tool Response Lab", page_icon="🧩", layout="wide")
st.title("Tool Response Lab")
st.caption("Topic 12 · Build and Integrate Tool Responses in Code")
st.markdown(
    "A hands-on dashboard for typed response envelopes, budget-aware observations, "
    "error handling, run-local caching and a ten-goal raw-versus-shaped ablation."
)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Assessment tasks", "5")
c2.metric("Ablation goals", "10")
c3.metric("Output budget cap", "600 tokens")
c4.metric("External API required", "No")

overview, tasks_tab, ablation_tab, guardrails_tab, traces_tab = st.tabs(
    ["Overview", "Run assessment tasks", "Ablation results", "Guardrails", "Traces"]
)

with overview:
    st.subheader("What this project demonstrates")
    st.markdown(
        """
        - **Response envelope:** every observation follows one predictable four-field contract.
        - **Budgeted observations:** tokenizer-aware truncation limits what is returned to the caller.
        - **Error taxonomy:** transient errors retry; user-fixable errors return actionable feedback; fatal errors stop.
        - **Caching:** identical tool calls are cached within one ToolObserver run and logged.
        - **Ablation:** a deterministic local benchmark compares raw and shaped results across ten goals.
        """
    )
    st.info(
        "This is an offline, reproducible engineering assessment. It uses a deterministic local "
        "benchmark rather than a remote LLM, so no API key or paid model call is needed."
    )
    st.subheader("Architecture")
    st.code(
        "Tool call → validation → timeout/retry policy → token shaping → response envelope\n"
        "                                     ↘ run-local cache + structured trace\n"
        "Raw / shaped observations → answer validation → success or quarantine",
        language="text",
    )

with tasks_tab:
    st.subheader("Execute each assessment task")
    st.caption("Each button runs the real Python implementation and writes a JSON trace.")
    for label, title, fn, description in TASKS:
        with st.container(border=True):
            left, right = st.columns([4, 1])
            with left:
                st.markdown(f"**{label} - {title}**")
                st.caption(description)
            with right:
                if st.button("Run task", key=f"run_{label}", type="primary"):
                    try:
                        with st.spinner(f"Running {title}..."):
                            _execute(label, fn)
                        st.success(f"{title} completed and trace saved.")
                    except Exception as exc:
                        st.error(f"{type(exc).__name__}: {exc}")
            result_key = f"result_{label}"
            if result_key in st.session_state:
                with st.expander(f"View {label} result", expanded=True):
                    st.json(st.session_state[result_key])
                    st.download_button(
                        f"Download {label} output",
                        data=st.session_state.get(f"output_{label}", ""),
                        file_name=f"{label.lower().replace(' ', '_')}_output.json",
                        mime="application/json",
                        key=f"download_{label}",
                    )

with ablation_tab:
    st.subheader("Raw versus budget-shaped observations")
    st.write(
        "The same ten fixed goals are tested with an 80-token context allowance. "
        "Raw oversized observations are rejected; shaped observations preserve the relevant answer."
    )
    if st.button("Run 10-goal ablation", key="run_ablation", type="primary"):
        try:
            with st.spinner("Running deterministic ten-goal experiment..."):
                result = run_ablation()
                st.session_state["ablation_result"] = result
                (TRACE_DIR / "task5_ablation.json").write_text(
                    json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
            st.success("Ablation completed.")
        except Exception as exc:
            st.error(f"{type(exc).__name__}: {exc}")

    ablation = st.session_state.get("ablation_result")
    if ablation:
        raw = ablation["raw"]
        shaped = ablation["shaped"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Raw success", f"{raw['successes']}/{raw['goals']}", f"{raw['success_rate']:.0%}")
        m2.metric("Shaped success", f"{shaped['successes']}/{shaped['goals']}", f"{shaped['success_rate']:.0%}")
        m3.metric("Success-rate delta", f"+{ablation['success_rate_delta']:.0%}")
        st.bar_chart(
            {
                "Successes": {
                    "Raw": raw["successes"],
                    "Shaped": shaped["successes"],
                },
                "Failures": {
                    "Raw": raw["goals"] - raw["successes"],
                    "Shaped": shaped["goals"] - shaped["successes"],
                },
            }
        )
        st.dataframe(
            [
                {"Mode": "Raw", "Successes": raw["successes"], "Goals": raw["goals"],
                 "Success rate": f"{raw['success_rate']:.0%}", "Observation tokens": raw["observation_tokens"]},
                {"Mode": "Shaped", "Successes": shaped["successes"], "Goals": shaped["goals"],
                 "Success rate": f"{shaped['success_rate']:.0%}", "Observation tokens": shaped["observation_tokens"]},
            ],
            use_container_width=True,
            hide_index=True,
        )
        with st.expander("Per-goal results"):
            st.json({"raw": raw["results"], "shaped": shaped["results"]})
        st.caption(ablation["note"])
    else:
        st.info("Run the ablation to display its metrics and per-goal evidence.")

with guardrails_tab:
    st.subheader("Required runtime guardrails")
    st.markdown(
        """
        The assessment also demonstrates bounded retries, per-call timeouts, a maximum
        iteration count, token-budget rejection, output quarantine and environment-only
        secret handling.
        """
    )
    if st.button("Run guardrail demonstration", key="run_guardrails", type="primary"):
        try:
            with st.spinner("Triggering the guardrail test cases..."):
                result = run_guardrails()
                st.session_state["guardrails_result"] = result
            st.success("Guardrail evidence generated.")
        except Exception as exc:
            st.error(f"{type(exc).__name__}: {exc}")
    guardrails = st.session_state.get("guardrails_result")
    if guardrails:
        st.json(guardrails)
    else:
        st.info("Run the guardrail demonstration to inspect retry, timeout, budget and quarantine evidence.")

with traces_tab:
    st.subheader("Structured execution evidence")
    trace_files = sorted(TRACE_DIR.glob("*")) if TRACE_DIR.exists() else []
    trace_files = [path for path in trace_files if path.is_file()]
    if trace_files:
        selected = st.selectbox("Trace file", [path.name for path in trace_files])
        selected_path = TRACE_DIR / selected
        raw_text = selected_path.read_text(encoding="utf-8")
        try:
            st.json(json.loads(raw_text))
        except json.JSONDecodeError:
            st.code(raw_text[-12000:])
        st.download_button(
            "Download selected trace",
            data=raw_text,
            file_name=selected,
            mime="application/json" if selected.endswith(".json") else "text/plain",
        )
        st.download_button(
            "Download all traces (ZIP)",
            data=_trace_zip(),
            file_name="tool_response_traces.zip",
            mime="application/zip",
        )
    else:
        st.info("No traces have been generated in this instance yet. Run a task first.")

st.divider()
st.caption(
    "Demo limitations: the ten-goal ablation uses a deterministic local evaluator, not a remote LLM. "
    "Render Free instances may sleep when idle and have ephemeral local storage."
)

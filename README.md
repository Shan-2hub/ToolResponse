# Topic 12 — Tool Responses

An offline, runnable implementation of response envelopes, token-budgeted observations,
error classification, per-run caching, and a raw-versus-shaped 10-goal ablation. No
remote model/API is needed; the ablation intentionally uses a deterministic local agent
so its results can be reproduced without credentials.

## Requirements and setup

- Python 3.10+
- Exact package versions: `tiktoken==0.9.0`, `pytest==8.3.5`

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

An ignored `.env` file is included with an empty `OPENAI_API_KEY` entry for future
API-backed work. This assessment does not need or load a key. Never commit credentials;
`.gitignore` excludes `.env`.

## Run the exercises

```powershell
python main.py task1       # Envelopes and error shape
python main.py task2       # Token-budgeted observation
python main.py task3       # Retryable/fatal/user-fixable taxonomy
python main.py task4       # Identical-call cache and cache-hit log
python main.py task5       # Raw vs shaped, 10 goal ablation
python main.py guardrails  # Retry, timeout, step limit, budget, quarantine evidence
python main.py all         # Run every exercise and write traces
python -m pytest -q
```

Each exercise prints JSON and writes a trace under `traces/`. The observer's trace
records every tool invocation using an argument hash, result status, error code, and
metadata, avoiding raw argument values in the trace. The cache is scoped to a
`ToolObserver` instance (one run). `cl100k_base` provides token counts and truncation.
Tool calls run in daemon workers with per-call timeouts; transient failures use at most
three exponential-backoff attempts. Tool errors use typed envelopes, invalid/budget
inputs are user-fixable, and non-retryable failures stop. The ablation validates answers
before acceptance and records rejected results in quarantine.

## Verification output

Recorded after running the project:

```text
.....                                                                    [100%]
5 passed in 0.24s
```

The test suite checks success and failure envelopes, enforced token budgets, cache hits,
retry and timeout handling, error classification, and all 10 ablation goals.

## Reflection (300+ words)

This implementation treats a tool response as an interface contract instead of an
unstructured string. Every observation has the same `ok`, `data`, `error`, and `meta`
fields, which lets a caller branch on status without guessing whether a tool returned
text, an exception, or a partial result. Error details carry a stable code, category,
message, and retryability flag. Transient connection failures and timeouts are retried
with capped exponential backoff; malformed inputs and oversized budgets return an
actionable user-fixable error; unexpected tool exceptions stop rather than being hidden.

Observation shaping uses the `cl100k_base` tokenizer, so the enforced limit is measured
in tokenizer units rather than characters. Oversized output is truncated before it is
returned, and metadata records the token count and whether truncation occurred. The
input-argument check and maximum configured output budget reject unreasonable requests
before work begins. Tool execution occurs on a daemon worker so a timed-out callable
cannot keep the process alive. Each `ToolObserver` owns its cache, keyed by tool name,
canonical arguments, and budget; changing the budget cannot accidentally reuse an
incompatible observation. Cache hits are visible in both logs and structured traces.

The ablation compares ten fixed goals under the same 80-token context allowance. In
raw mode the noisy result exceeds that allowance and is rejected before the local agent
can inspect it. In shaped mode the relevant answer is kept at the front of the
observation, which fits the budget and can be validated. The measured result therefore
shows the effect of budget enforcement and shaping in a controlled, repeatable setting,
not a claim about a general-purpose language model. Validation is explicit: an answer
must match the expected value; otherwise the result is quarantined and not counted as
success. A hard step cap is included in the guardrail run.

The main limitation is that this is a local deterministic benchmark, not an integration
with a remote LLM agent. That is deliberate for this topic: it keeps credentials out of
the project and makes tests reproducible. A follow-up could replace the local goal solver
with a model-backed agent, add provider-specific rate-limit classification, and compare
latency and token cost across repeated runs. Such work should retain the same response
contract, validation boundary, trace structure, and environment-only secret handling.

## Submission items not generated here

A public GitHub repository and Loom/YouTube recording require your own accounts and
publishing actions. This folder contains the source, tests, generated traces, evidence
commands, and reflection; publish it only after reviewing the outputs and confirming no
credentials were added.


## Interactive dashboard and deployment

The Streamlit dashboard exposes:
- Overview of the response-shaping architecture.
- Buttons for Tasks 1-5 that call the real assessment functions and write traces.
- A ten-goal ablation results view with raw-versus-shaped success metrics.
- Guardrail demonstration and JSON trace browser/downloads.

Live application: https://tool-response-lab.onrender.com

Render service: https://dashboard.render.com/web/srv-dcpqfg4ipgvc73blmveg

The hosted dashboard is deployed on Render Free in Frankfurt with Python 3.11.11.
It is fully offline and does not require an API key. Render Free instances may sleep
after inactivity and use ephemeral local storage, so traces created interactively in
the hosted instance are temporary; committed repository traces remain durable.

For local dashboard development:

```bash
python -m pip install -r requirements-web.txt
streamlit run app.py
```

Deployment settings and smoke-test instructions are in [DEPLOYMENT.md](DEPLOYMENT.md).

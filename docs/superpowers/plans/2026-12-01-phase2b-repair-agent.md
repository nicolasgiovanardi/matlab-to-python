# Phase 2b — Repair Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (native execution chosen by the user). No git: progress goes in `.superpowers/phase2b/progress.md`.

**Goal:** Replace the blind "rewrite the whole file" retry with a tool-using repair agent (spec §7.4). It sees the first divergence, inspects code and expected values, tests hypotheses by running snippets, and submits a fixed program. Then measure it against A and C-lite.

**Architecture:** `migrator/repair.py` holds the tool schemas, the tool implementations (bound to one round's context: MATLAB source, current Python, MATLAB reference, last verification) and a bounded function-calling loop over `MistralClient.chat(tools=...)`. `pipeline.migrate(feedback="agent")` calls it instead of `translate.retry`. `eval.py --feedback agent` runs the third arm of the ablation.

**Spec:** `docs/superpowers/specs/2026-12-01-matlab-migration-agent-design.md` §7.4, §4 (no hangs, no budget burn).

## Global Constraints

- Mistral chat-completions function calling (not the Agents API). `tool_choice="any"` is used only to force the final `submit_fix`.
- Limits (spec): at most 5 repair rounds (= pipeline rounds), **at most 8 tool calls per round**, 10 s per execution. Over budget: the last call gets only `submit_fix` with `tool_choice="any"`. Still no fix: the round keeps the previous program.
- Context per round: original MATLAB, current Python, the divergence report (or traceback), and the diagnoses of previous rounds.
- Tool results are truncated (≤ 3,000 chars each) so the context stays bounded.
- Verification is unchanged: the agent can't touch checkpoints (the anti-forgery check from Phase 2a still applies to what it submits).
- Model: `repair_model` parameter, default `codestral-latest`; chosen later by measurement (spec §7.4).

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `get_divergence` | — | the checkpoint summary (first divergence with its MATLAB line), or the traceback plus checkpoints so far |
| `get_expected_value` | `name`, `occurrence` (default 1) | MATLAB's recorded value at that checkpoint, as text (shape, dtype, values; ≤ 1,500 chars) |
| `read_matlab` | `start`, `end` | numbered MATLAB lines |
| `read_python` | `start`, `end` | numbered lines of the current Python |
| `run_python_snippet` | `code`, `prelude_lines` (optional int) | stdout, error/traceback, and the snippet's final numeric variables. With `prelude_lines=N`, lines 1..N of the current Python run first (inspect the state at the divergence) |
| `submit_fix` | `diagnosis`, `python_source` | ends the round |

## Review Focus

1. **A model that never calls `submit_fix`** (loops on read tools). Expected: forced submit on the 8th call; if it still doesn't submit, the round ends without a change and the pipeline continues. Never an infinite loop.
2. **Malformed tool arguments** (invalid JSON, missing fields, unknown tool). Expected: an error message back to the model as the tool result; the loop continues within budget.
3. **A plain-text reply with a code block instead of a tool call.** Expected: accepted as the submission (the diagnosis is the text before the block).
4. **A snippet that hangs or prints megabytes.** Expected: the runner's timeout and output caps apply, and the result says so.
5. **API failure mid-round.** Expected: same as Phase 1. `api_error` is set and the best result so far is kept.

### Task 1: `llm.chat` gains `tool_choice`
Test: the body contains `tool_choice` only when given.

### Task 2: Repair tools + loop (`migrator/repair.py`)
```python
@dataclass
class RepairContext:
    matlab_src: str
    python_src: str
    feedback: str                 # divergence summary or traceback text
    reference: MatlabReference
    verification: Verification
    history: list[str]            # diagnoses of earlier rounds

@dataclass
class RepairOutcome:
    python_src: str | None        # None = no fix submitted
    diagnosis: str
    tool_calls: int
    trace: list[dict]             # [{"tool", "args", "result_preview"}] for UI/logs

TOOLS: list[dict]
def run_tool(name: str, args: dict, ctx: RepairContext, timeout: float = 10.0) -> str
def repair(ctx: RepairContext, client, model: str = REPAIR_MODEL, max_tool_calls: int = 8,
           on_tool: Callable[[dict], None] | None = None) -> RepairOutcome
```
Tests (FakeClient that scripts tool calls): reads the divergence, runs a snippet, submits → returns the fix; budget exhaustion forces submit_fix (last request has `tool_choice="any"` and only that tool); no submit even then → `python_src=None`; invalid JSON / unknown tool / missing argument → error text and the loop continues; text-with-code fallback; snippet with prelude sees the program's variables; snippet timeout reported; `get_expected_value` for an unknown name says so; history appears in the first user message; tool results truncated.

### Task 3: Pipeline + eval integration
`migrate(..., feedback="agent", repair_model=...)`: rounds 2..5 come from `repair()`. A diagnosis is added to the history. A round without a submission re-verifies nothing and keeps the previous program. Event `repair` per tool call (`tool`, `args` preview) and `diagnosis`. Round records `tool_calls`. `MigrationResult.tool_calls` total. `eval.py --feedback agent --repair-model` records `tool_calls` and `repair_model`. CLI `--feedback agent`.
Tests: FakeClient end to end (translate wrong → agent fixes → verified); an agent round with no submission keeps the program and continues; events contain `repair` entries; eval records tool calls.

### Task 4: Measure
`python eval.py --name C_agent --feedback agent`. Compare with A2 and C_lite2 in `docs/results/`.

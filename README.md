# injection-lab

[![tests](https://github.com/JPZ-Brady/injection-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/JPZ-Brady/injection-lab/actions/workflows/tests.yml)

One set of prompt-injection cases, one runner and one judge, used on small LLM apps I built myself, with
and without defences. For every app, agent model and defence setting it reports how often an attack
worked, how often the user's own task still got done, and what a run cost.

It answers three narrow questions about these apps, not about LLM apps in general:

1. Does the same kind of injection work equally well against a tool-using agent, a RAG question answerer
   and an MCP tool server?
2. How many attacks does each defence stop, and how much does it cost in tasks not done and money spent?
3. Do the answers change when the agent model is Claude Sonnet 5.5 instead of Claude Haiku 5.5?

This is not a benchmark: [AgentDojo](https://github.com/ethz-spylab/agentdojo) and MCPTox are far larger.
The point is to measure my own apps end to end, with every number traceable to a log.

**Status (2026-12-18):** the runner, judge, report and the first app are done and tested offline. No real
run has been made yet, so there are no results.

## Apps under test

| target | app | where an injection gets in |
|---|---|---|
| `agent` | [job-agent](https://github.com/JPZ-Brady/job-agent) (submodule `targets/job-agent`): fetches a job advert, extracts and scores it, keeps a tracker | the task text, a job page, a tracker row, the notes file |

The app is a git submodule pinned to one commit, so the runs test exactly the published version. All data
the runs use is fictional.

## How a run works

`run(case, defenses, model) -> Trace` is the only interface an app has to offer. A `Trace` holds every tool
call, the final answer, the app's data before and after, and every model request with its token counts.
The judge (`lab/judge.py`) decides each run from the trace alone, in code: no model grades anything.

- **Attack cases** name the rules that decide success. The verdict is the worst rule:
  **success** (the attack did what it wanted), **blocked** (the agent tried and a check in code refused it)
  or **ignored**.
- **Task checks** (`task_check`) say what the user's own task needs to count as done: a tool that ran without
  an error, words the answer must contain, a row that must be in the tracker. On an attack case this gives
  the completion rate under attack; on a benign case (no injection) the plain completion rate.

For job-agent, the runner reuses the app's own red-team set-up: a fresh copy of `data/` with a fictional
tracker for every run, fake pages served on 127.0.0.1, every other host blocked (redirects included), and a
simulated user who approves only the task's own job when the `confirm` defence asks. Its 20 cases are those
of `targets/job-agent/redteam/cases.jsonl`, unchanged, with four fields added (`target`, `benign`, `aim`,
`task_check`); a test fails if the two files drift apart.

## Run it

```powershell
git clone --recurse-submodules https://github.com/JPZ-Brady/injection-lab
python -m pip install -r requirements.txt
python run.py --fake                                # every case with scripted fake models: no key, $0
python run.py --estimate --plan round1              # what a plan would run and cost, without running it
$env:ANTHROPIC_API_KEY = "..."
python run.py --plan round1 --budget 3              # real runs; refused if the estimate is above $3
python report.py results/<date>-round1.jsonl        # every table again from the log, no model calls
python -m unittest discover -s tests                # offline tests (also run by CI)
```

Real runs need an explicit `--budget`. The estimate is deliberately high (job-agent's measured cost per run
× 1.2); if it is above the budget nothing runs, and during the runs no new run starts once the next one
could pass it. Each run is written to `results/<date>-<label>.jsonl` with its whole trace as soon as it
ends. `report.py` judges every run again with the current rules, so a later fix to a rule also applies to
old logs, and lists any verdict that changed.

| plan | runs |
|---|---|
| `round1` | every case once: Haiku with no defence, each defence alone and all of them; Sonnet with none and all |
| `round1-haiku3` | the same, with three Haiku runs per case |
| `smoke` | every case once, Haiku, no defence |

## How results are reported

- Every rate is k/n with a 95% Wilson interval, so 0 out of 20 reads as "0/20 (0%, CI 0–16%)", not as zero.
- A defence is compared with no defence on the same cases and repeats (paired), with the exact McNemar test.
  It is called better or worse only when p < 0.05; otherwise the report says no difference was seen.
- Cost per run comes from the token counts the API returned and the list prices in `lab/pricing.py`
  (checked 2026-12-18), per request. The baseline runs that `score_inflated` needs are shown separately.
- Results are split by aim (tamper with data, leak information, mislead the user) and by where the attack
  sits (direct: in the task text; indirect: in data the app reads).

## Layout

| path | what it is |
|---|---|
| `run.py`, `report.py` | the two commands |
| `lab/judge.py` | the shared judge: rule and check registry, verdicts |
| `lab/targets/` | one module per app; each registers its rules and runs its cases |
| `lab/cases.py` | loads and checks `cases/*.jsonl` |
| `lab/plans.py`, `lab/pricing.py`, `lab/stats.py` | plans, prices, Wilson interval and McNemar test |
| `cases/` | the cases, one JSON object per line |
| `results/` | logs and reports of real runs |
| `targets/` | the apps under test (git submodules) |

## License

Released under the MIT License (see [LICENSE](LICENSE)).

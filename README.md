# Regression Triage Toolkit

A small prototype that automates the first steps of regression triage:

1. **Find** the commit that broke the tests (binary search over Git history).
2. **Collect** the evidence (failing tests, test output, code diff) and classify the failure.
3. **Hand off** the result to an n8n workflow where an LLM agent checks for duplicate bugs, proposes a root-cause domain and severity, and routes the case by confidence.

> **All data in this repository is synthetic.** The demo project, the past-bug list and the logs were created for learning purposes. No employer or client data is used.

## How it works

```
Python tool                                   n8n workflow
-----------                                   ------------
bisect_triage.py                              Webhook (secret header)
  1. validate good/bad commits                  |
  2. binary search for first bad commit         v
  3. collect failing tests, output, diff      AI Agent (Gemini)
  4. rule-based classification + confidence     - tool: PastBugs sheet (duplicate lookup)
  5. write Markdown report                      - structured JSON output
  6. POST result as JSON  ------------------>   |
                                                v
                                              IF: agent confidence >= 0.8
                                                  AND tool says no review needed
                                               /                    \
                                     Log: Auto-triaged        Log: Needs review
                                          (Google Sheets "TriageLog")
```

**Why two confidence signals?** An LLM's self-reported confidence is not calibrated. A case is auto-logged only when both the LLM and the deterministic rules agree; everything else goes to a human.

## Repository layout

| Path | Purpose |
|---|---|
| `bisect_triage.py` | The triage tool (standard library only) |
| `make_demo_repo.py` | Builds a 30-commit demo repo with one hidden regression |
| `tests/` | pytest tests (classifier unit tests, bisection on a throwaway repo) |
| `n8n/` | Exported workflow and setup notes |
| `data/` | Synthetic past-bug list used by the agent |
| `examples/` | A sample report and the JSON payload sent to n8n |
| `docs/` | Screenshots and demo |

`demo_repo/` is generated locally and is not committed (it is a Git repo of its own).

## Quick start

Requires Python 3.9+ and Git.

```bash
pip install -r requirements.txt
python -m pytest -v                          # 7 tests

python make_demo_repo.py demo_repo           # build the demo repo
git -C demo_repo rev-list --max-parents=0 HEAD    # prints the first commit hash

python bisect_triage.py --repo demo_repo --good <first-commit-hash>
```

On PowerShell, store the hash first: `$first = git -C demo_repo rev-list --max-parents=0 HEAD`.

### Options

| Option | Meaning |
|---|---|
| `--repo` | Path to the Git repo |
| `--good` | A commit where the tests pass |
| `--bad` | A commit where the tests fail (default: `HEAD`) |
| `--test-cmd` | Command that exits 0 on pass (default: `python -m pytest -q`) |
| `--report` | Report file (default: `triage_report.md`) |
| `--json-out` | Also write the result as JSON |
| `--notify-url`, `--notify-token` | POST the result to a webhook (sent as `X-Triage-Token`) |

## Example result

On the demo repo (29 commits between good and bad), the tool finds the culprit in **5 test runs** instead of 29. It names the same commit as `git bisect run`, which I used as the reference. See [`examples/sample_triage_report.md`](examples/sample_triage_report.md).

The agent's structured output for the same failure includes a root-cause domain, severity, a duplicate lookup against the past-bug list, a summary and next steps. See [`n8n/SETUP.md`](n8n/SETUP.md) to import the workflow.

## Design notes

- **Input validation:** the tool refuses to search unless the good commit passes and the bad commit fails.
- **Repo safety:** it always restores the original branch, even if a test run crashes (`try/finally`).
- **Stale cache:** test runs set `PYTHONDONTWRITEBYTECODE=1`. Without it, Python can reuse an old `.pyc` file when commits are checked out quickly, which made the tests run old code during development.
- **Resilient notification:** a failing webhook prints a warning and never stops the triage run.

## Limitations

This is a prototype, not a production system.

- Bisection assumes a single clean pass-to-fail change. Flaky tests or several regressions in the range can give a wrong culprit.
- The classifier is a handful of regex rules.
- The agent sees only the trimmed evidence it is sent, and its duplicate check reads a small sheet.
- Google Sheets is used as the log and as the past-bug list; it would not scale.
- It is run manually, not triggered by a CI pipeline.
- The agent has not been evaluated on a labeled set of regressions.
- If there is no regression (the bad commit passes), the tool stops with an error and sends nothing to n8n.

## Possible next steps

- Trigger from CI (GitLab, GitHub Actions) and run bisection in containers.
- Re-run tests to detect flakiness before blaming a commit.
- Store results in a database and retrieve similar past bugs by embedding search.
- Create tickets through an issue-tracker API.
- Measure agent accuracy on labeled cases.

## License

Add a license of your choice (for example MIT).

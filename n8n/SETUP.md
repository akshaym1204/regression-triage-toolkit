# n8n workflow setup

This workflow receives the result from `bisect_triage.py`, asks an LLM agent to analyse it, and logs the case to Google Sheets.

```
Webhook -> AI Agent (Gemini + PastBugs sheet tool + structured output) -> IF -> Log - Auto / Log - Review
```

All data is synthetic. Do not send real employer or client logs, diffs or signals to this workflow.

## 1. Prepare the Google Sheet

Create a spreadsheet named **Triage Demo** with two tabs.

**`PastBugs`**: import `data/past_bugs_sample.csv` (the agent's reference list of past bugs).

**`TriageLog`**: create this header row exactly:

```
Time | Commit | Message | FailedTests | ToolCategory | ToolConfidence | AgentDomain | Severity | DuplicateOf | AgentConfidence | Summary | NextSteps | Status
```

## 2. Import the workflow

1. In n8n, create a new workflow and choose **Import from file**.
2. Select `n8n/triage_workflow.json`.

## 3. Add your own credentials

Credentials are not stored in the export. Create and attach these:

| Node | Credential |
|---|---|
| Webhook | **Header Auth**: Name `X-Triage-Token`, Value = a long random secret you choose |
| Gemini Chat Model | Google Gemini (PaLM) API key from Google AI Studio |
| PastBugs tool, Log - Auto, Log - Review | Google Sheets account (OAuth) |

Then re-select the **document** (`Triage Demo`) and **sheet** (`PastBugs` or `TriageLog`) in each Google Sheets node.

## 4. Node settings (summary)

- **Webhook:** POST, path `triage`, Header Auth, respond immediately.
- **AI Agent:** system message tells the agent to use only the supplied evidence, call the PastBugs tool first, pick a root-cause domain from a fixed list, use a severity rubric and return a confidence. Structured Output Parser returns `root_cause_domain`, `severity`, `duplicate_of`, `summary`, `next_steps`, `confidence`.
- **IF:** true when `output.confidence >= 0.8` and the tool's `needs_human_review` is `false`.
- **Log - Auto / Log - Review:** append a row to `TriageLog` with Status `Auto-triaged` or `Needs review`.

## 5. Run it

1. Open the Webhook node and click **Listen for test event** (use the **Test URL**).
2. From the repo root:

```bash
python make_demo_repo.py demo_repo
# PowerShell: $first = git -C demo_repo rev-list --max-parents=0 HEAD
python bisect_triage.py --repo demo_repo --good <first-commit-hash> \
  --notify-url "<YOUR_N8N_TEST_WEBHOOK_URL>" --notify-token "<YOUR_SECRET>"
```

3. The tool should print `Webhook notified (HTTP 200)`, and a row should appear in `TriageLog`.

To test the human-review path, send a low-confidence payload (set `needs_human_review` to `true` and `confidence` to `0.2`). See `examples/sample_payload.json` for the payload shape.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| HTTP 403 | Header Auth name or value does not match the `--notify-token` |
| HTTP 404 | The Test URL only works while the node is listening; click Listen again |
| No data in the next node | Check the path `$json.body...` in the Webhook output |
| Sheets error | Tab names and header names must match exactly |
| Agent output empty | Check the Gemini credential and that the Output Parser is attached |

## Security notes

- Never commit your webhook secret, API keys or real webhook URLs.
- Before publishing an export, search the JSON for secrets, e-mail addresses and document IDs.
- The workflow is a prototype. LLM output (including its confidence) can be wrong, which is why uncertain cases go to human review.

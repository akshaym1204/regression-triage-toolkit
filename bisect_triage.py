import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.request
from datetime import datetime

FENCE = "`" * 3   # three backticks, built in code so the file has no fence characters in it


def parse_args():
    parser = argparse.ArgumentParser(description="Find the commit that broke the tests.")
    parser.add_argument("--repo", required=True, help="path to the git repo")
    parser.add_argument("--good", required=True, help="a commit where tests pass")
    parser.add_argument("--bad", default="HEAD", help="a commit where tests fail (default: HEAD)")
    parser.add_argument("--test-cmd", default=f'"{sys.executable}" -m pytest -q',
                        help="command that returns 0 on pass")
    parser.add_argument("--report", default="triage_report.md", help="output report file")
    parser.add_argument("--json-out", default=None, help="also write the result as JSON")
    parser.add_argument("--notify-url", default=None, help="POST the result to this webhook (e.g. n8n)")
    parser.add_argument("--notify-token", default=None, help="secret sent as X-Triage-Token header")
    return parser.parse_args()


def run(repo, cmd):
    # Don't write .pyc cache files: stale caches can make tests use old code
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(cmd, cwd=repo, capture_output=True, text=True, env=env)


def git(repo, *args):
    return run(repo, ["git", *args])


def tests_pass(repo, test_cmd):
    return run(repo, shlex.split(test_cmd)).returncode == 0


def resolve(repo, ref):
    result = git(repo, "rev-parse", "--verify", ref)
    if result.returncode != 0:
        sys.exit(f"ERROR: '{ref}' is not a valid commit in {repo}")
    return result.stdout.strip()


def commits_between(repo, good, bad):
    """Commits after 'good' up to and including 'bad', oldest first."""
    out = git(repo, "rev-list", "--reverse", f"{good}..{bad}").stdout
    return out.split()


def find_first_bad(repo, commits, test_cmd):
    lo, hi = 0, len(commits) - 1      # commits[hi] is known to FAIL
    step = 0
    while lo < hi:
        mid = (lo + hi) // 2
        git(repo, "checkout", "-q", commits[mid])
        ok = tests_pass(repo, test_cmd)
        step += 1
        print(f"step {step}: tested {commits[mid][:7]} (index {mid}) -> {'PASS' if ok else 'FAIL'}")
        if ok:
            lo = mid + 1
        else:
            hi = mid
    return commits[lo], step


def classify_failure(test_output):
    """Rule-based failure classifier. Returns (category, confidence 0-1)."""
    text = test_output or ""
    if re.search(r"ModuleNotFoundError|ImportError|SyntaxError", text):
        return "Build/Import error", 0.95
    if re.search(r"assert \[\] ==", text):
        return "Detection failure (expected anomaly not found)", 0.85
    if re.search(r"TimeoutError|timed out", text, re.IGNORECASE):
        return "Timeout", 0.80
    if "AssertionError" in text:
        return "Assertion failure (logic or threshold change)", 0.60
    return "Unclassified", 0.20


def collect_evidence(repo, culprit, test_cmd):
    """Gather everything we know about the culprit commit."""
    info = git(repo, "show", "--no-patch",
               "--format=%H%n%an%n%ad%n%s", culprit).stdout.splitlines()
    stat = git(repo, "show", "--format=", "--stat", culprit).stdout.strip()
    patch = git(repo, "show", "--format=", "-U1", culprit).stdout.strip()

    git(repo, "checkout", "-q", culprit)               # re-run the tests AT the culprit
    test_run = run(repo, shlex.split(test_cmd))
    output = (test_run.stdout + test_run.stderr).strip()
    failed = re.findall(r"FAILED (\S+)", output)       # e.g. test_metrics.py::test_spike_found

    category, confidence = classify_failure(output)
    return {
        "category": category, "confidence": confidence,
        "hash": info[0], "author": info[1], "date": info[2], "message": info[3],
        "stat": stat, "patch": patch, "test_output": output, "failed_tests": failed,
    }


def write_report(path, ev, good, bad, steps, total):
    failed_bullets = "\n".join(f"- `{t}`" for t in ev["failed_tests"]) or "- (none parsed)"
    failed_inline = ", ".join(ev["failed_tests"]) or "n/a"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        "# Regression Triage Report",
        "",
        f"Generated: {now}",
        "",
        "## Summary",
        f"- **Culprit commit:** `{ev['hash'][:10]}`",
        f"- **Message:** {ev['message']}",
        f"- **Author:** {ev['author']}",
        f"- **Date:** {ev['date']}",
        f"- **Search range:** `{good[:7]}` (good) to `{bad[:7]}` (bad), {total} commits",
        f"- **Test runs needed:** {steps}",
        "",
        "## Classification",
        f"- **Category:** {ev['category']}",
        f"- **Confidence:** {ev['confidence']:.0%}"
        + ("" if ev["confidence"] >= 0.8 else "  (below 80%: needs human review)"),
        "",
        "## Failing tests at the culprit",
        failed_bullets,
        "",
        "## Test output",
        FENCE,
        ev["test_output"],
        FENCE,
        "",
        "## Files changed",
        FENCE,
        ev["stat"],
        FENCE,
        "",
        "## Code change",
        FENCE + "diff",
        ev["patch"],
        FENCE,
        "",
        "## Ticket draft",
        f"**Title:** Regression introduced by \"{ev['message']}\" ({ev['hash'][:7]})",
        "",
        f"**Description:** Automated bisection identified commit `{ev['hash'][:7]}` "
        f"by {ev['author']} as the first commit where the test suite fails. "
        f"Failing tests: {failed_inline}.",
        "",
        "**Suggested next step:** confirm the intent of the change with the author, "
        "then fix or revert.",
        "",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def build_payload(ev, steps, total):
    """The result as a plain dictionary: used for the JSON file and the webhook."""
    data = {k: ev[k] for k in ("hash", "author", "date", "message", "category",
                               "confidence", "failed_tests")}
    data["test_runs"] = steps
    data["commits_searched"] = total
    data["needs_human_review"] = ev["confidence"] < 0.8
    data["test_output"] = ev["test_output"][:3000]    # keep the message small
    data["patch"] = ev["patch"][:3000]
    return data


def write_json(path, ev, steps, total):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(build_payload(ev, steps, total), f, indent=2)


def notify(url, token, payload):
    """POST the payload as JSON. Never crash the tool if the webhook is down."""
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Triage-Token"] = token
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"Webhook notified (HTTP {resp.status})")
    except Exception as exc:
        print(f"WARNING: could not notify webhook: {exc}")


def main():
    args = parse_args()
    repo = args.repo

    good = resolve(repo, args.good)
    bad = resolve(repo, args.bad)

    start = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if start == "HEAD":
        start = git(repo, "rev-parse", "HEAD").stdout.strip()

    try:
        git(repo, "checkout", "-q", good)
        good_ok = tests_pass(repo, args.test_cmd)
        git(repo, "checkout", "-q", bad)
        bad_ok = tests_pass(repo, args.test_cmd)

        print(f"good {good[:7]}: {'PASS' if good_ok else 'FAIL'}")
        print(f"bad  {bad[:7]}: {'PASS' if bad_ok else 'FAIL'}")

        if not good_ok or bad_ok:
            sys.exit("ERROR: need good=PASS and bad=FAIL for bisection to work.")

        commits = commits_between(repo, good, bad)
        print(f"Searching {len(commits)} commits...")
        culprit, steps = find_first_bad(repo, commits, args.test_cmd)

        evidence = collect_evidence(repo, culprit, args.test_cmd)
        write_report(args.report, evidence, good, bad, steps, len(commits))

        if args.json_out:
            write_json(args.json_out, evidence, steps, len(commits))
        if args.notify_url:
            notify(args.notify_url, args.notify_token,
                   build_payload(evidence, steps, len(commits)))

        print(f"\nFirst bad commit: {evidence['hash'][:7]}  {evidence['message']}")
        print(f"Category: {evidence['category']} ({evidence['confidence']:.0%})")
        print(f"Found in {steps} test runs. Report written to: {args.report}")
    finally:
        git(repo, "checkout", "-q", start)
        print(f"Restored repo to: {start[:7]}")


if __name__ == "__main__":
    main()

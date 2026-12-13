"""Builds a demo git repo with ~30 commits; ONE commit silently breaks a test.
Generic domain: anomaly detection on service-latency metrics (synthetic only).
Usage: python make_demo_repo.py [target_dir]   -> prints the good/bad commit hashes
Your job: write bisect_tool.py that finds the culprit WITHOUT reading this file."""
import subprocess, sys, pathlib, shutil, random

target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "demo_repo")
if target.exists():
    shutil.rmtree(target)
target.mkdir(parents=True)

def git(*a):
    return subprocess.run(["git", *a], cwd=target, check=True, capture_output=True, text=True).stdout.strip()

def write(name, text):
    (target / name).write_text(text)

def commit(msg):
    git("add", "-A")
    git("commit", "-q", "-m", msg)
    return git("rev-parse", "HEAD")

git("init", "-q")
git("config", "user.email", "dev@example.com")
git("config", "user.name", "Demo Dev")

METRICS = '''"""Latency metrics helpers (synthetic demo)."""

WINDOW = {window}
SPIKE_FACTOR = {factor}


def moving_average(values, window=WINDOW):
    out = []
    for i in range(len(values)):
        chunk = values[max(0, i - window + 1): i + 1]
        out.append(sum(chunk) / len(chunk))
    return out


def detect_spikes(values, factor=SPIKE_FACTOR):
    """Return indices where value exceeds factor x the average of the series."""
    avg = sum(values) / len(values)
    return [i for i, v in enumerate(values) if v > factor * avg]
{extra}'''

TEST = '''from metrics import moving_average, detect_spikes

SERIES = [100, 102, 98, 101, 99, 400, 100, 103, 97, 101]


def test_spike_found():
    assert detect_spikes(SERIES) == [5]


def test_no_false_positive_on_flat_series():
    assert detect_spikes([100] * 10) == []


def test_moving_average_length():
    assert len(moving_average(SERIES)) == len(SERIES)
'''

extras = [
 '\n\ndef p95(values):\n    s = sorted(values)\n    return s[int(0.95 * (len(s) - 1))]\n',
 '\n\ndef summarize(values):\n    return {"n": len(values), "max": max(values)}\n',
 '\n\ndef min_value(values):\n    return min(values)\n',
]
write("metrics.py", METRICS.format(window=3, factor=2.0, extra=""))
write("test_metrics.py", TEST)
write("README.md", "# latency-metrics (demo)\n")
first = commit("Initial commit: metrics helpers and tests")

REGRESSION_AT = 19        # commit number that breaks the tests (hidden from the tool)
hashes = [first]
random.seed(7)
for n in range(2, 31):
    cur_extra = "".join(extras[: min(len(extras), n // 8)])
    factor = 2.0
    if n >= REGRESSION_AT:
        factor = 6.0      # the "innocent-looking" tuning change that hides the spike
    write("metrics.py", METRICS.format(window=3, factor=factor, extra=cur_extra))
    write("CHANGELOG.md", "\n".join(f"- change {i}" for i in range(1, n + 1)) + "\n")
    msg = f"Tune thresholds for service profile (#{n})" if n == REGRESSION_AT else f"Routine update #{n}"
    hashes.append(commit(msg))

print("repo      :", target.resolve())
print("good      :", hashes[0], "(first commit)")
print("bad       :", hashes[-1], "(HEAD)")
print("commits   :", len(hashes))

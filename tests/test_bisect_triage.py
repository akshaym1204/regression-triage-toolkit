import subprocess
import sys

import bisect_triage as step7

# ---------- unit tests: pure functions, no git needed ----------

def test_classify_detection_failure():
    cat, conf = step7.classify_failure("E       assert [] == [5]")
    assert cat.startswith("Detection failure")
    assert conf >= 0.8


def test_classify_import_error():
    cat, _ = step7.classify_failure("ModuleNotFoundError: No module named 'x'")
    assert cat == "Build/Import error"


def test_classify_generic_assertion_is_low_confidence():
    cat, conf = step7.classify_failure("AssertionError: 1 != 2")
    assert "Assertion failure" in cat
    assert conf < 0.8          # below the 80% rule -> human review


def test_classify_unknown_text():
    assert step7.classify_failure("all good")[0] == "Unclassified"


def test_classify_empty_input():
    assert step7.classify_failure("")[0] == "Unclassified"


# ---------- integration test: builds a tiny throwaway git repo ----------

def make_repo(path, n_commits=8, bad_from=5):
    """VALUE is 1 until commit `bad_from`, then 99. check.py fails if VALUE > 10."""
    def git(*a):
        subprocess.run(["git", *a], cwd=path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "Tester")
    (path / "check.py").write_text(
        "import sys\nfrom value import VALUE\nsys.exit(1 if VALUE > 10 else 0)\n")
    hashes = []
    for n in range(1, n_commits + 1):
        (path / "value.py").write_text(f"VALUE = {99 if n >= bad_from else 1}\n# {n}\n")
        git("add", "-A")
        git("commit", "-q", "-m", f"commit {n}")
        h = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path,
                           capture_output=True, text=True).stdout.strip()
        hashes.append(h)
    return hashes


def test_find_first_bad_on_toy_repo(tmp_path):
    hashes = make_repo(tmp_path, n_commits=8, bad_from=5)
    cmd = f'"{sys.executable}" check.py'
    commits = step7.commits_between(str(tmp_path), hashes[0], hashes[-1])
    culprit, steps = step7.find_first_bad(str(tmp_path), commits, cmd)
    assert culprit == hashes[4]            # commit number 5
    assert steps <= 3                      # binary search, not a linear scan


def test_resolve_rejects_bad_commit(tmp_path):
    make_repo(tmp_path)
    try:
        step7.resolve(str(tmp_path), "does-not-exist")
        assert False, "should have exited"
    except SystemExit:
        pass
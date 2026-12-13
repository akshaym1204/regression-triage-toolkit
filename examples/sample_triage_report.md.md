# Regression Triage Report

Generated: 2026-12-13 14:13

## Summary
- **Culprit commit:** `e138940eee`
- **Message:** Tune thresholds for service profile (#19)
- **Author:** Demo Dev
- **Date:** Sun Dec 13 10:45:43 2026 +0530
- **Search range:** `4db45b9` (good) to `1149576` (bad), 29 commits
- **Test runs needed:** 5

## Classification
- **Category:** Detection failure (expected anomaly not found)
- **Confidence:** 85%

## Failing tests at the culprit
- `test_metrics.py::test_spike_found`

## Test output
```
F..                                                                      [100%]
================================== FAILURES ===================================
______________________________ test_spike_found _______________________________

    def test_spike_found():
>       assert detect_spikes(SERIES) == [5]
E       assert [] == [5]
E         
E         Right contains one more item: 5
E         Use -v to get more diff

test_metrics.py:7: AssertionError
=========================== short test summary info ===========================
FAILED test_metrics.py::test_spike_found - assert [] == [5]
1 failed, 2 passed in 0.10s
```

## Files changed
```
CHANGELOG.md | 1 +
 metrics.py   | 2 +-
 2 files changed, 2 insertions(+), 1 deletion(-)
```

## Code change
```diff
diff --git a/CHANGELOG.md b/CHANGELOG.md
index 3de2fea..331600f 100644
--- a/CHANGELOG.md
+++ b/CHANGELOG.md
@@ -18 +18,2 @@
 - change 18
+- change 19
diff --git a/metrics.py b/metrics.py
index 7e96de3..07d9267 100644
--- a/metrics.py
+++ b/metrics.py
@@ -3,3 +3,3 @@
 WINDOW = 3
-SPIKE_FACTOR = 2.0
+SPIKE_FACTOR = 6.0
```

## Ticket draft
**Title:** Regression introduced by "Tune thresholds for service profile (#19)" (e138940)

**Description:** Automated bisection identified commit `e138940` by Demo Dev as the first commit where the test suite fails. Failing tests: test_metrics.py::test_spike_found.

**Suggested next step:** confirm the intent of the change with the author, then fix or revert.

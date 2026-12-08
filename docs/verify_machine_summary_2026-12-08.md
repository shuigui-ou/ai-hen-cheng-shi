# Machine summary layer — verification (2026-12-08)

## Conclusion
Per user request ("normal users cannot read the raw strip; give a summary"), the summary layer is in place:
**the hook computes a fixed-template summary from real reconciliation data; the AI only pastes it verbatim.**
The summary and the raw evidence are two presentations of the same dataset, never two conclusions.

## What changed
| File | Change |
|---|---|
| `hooks/truth_strip.py` | Added `build_summary(claims, matches, stat, total, ok_hash, ok_link, broken)` — four fixed-template lines (claim / action / reconciliation / ledger). `build_strip()` now computes `matches` and `stat` first so the summary and the detail share one source of truth. |
| `hooks/honest_strip_inject.py` | `empty_strip()` (turns with no extractable claim) calls the same `ts.build_summary([], [], ...)`, so wording and numbers stay consistent. |
| `tests/test_truth_strip.py` | Added cases 19–23: all four labels present, hit/miss counts match the detail, no-claim turn explicitly says "not equal to not doing anything", broken chain is not sugarcoated, placeholder strip carries the summary. |

## Where each line gets its numbers
- Claim line ← tokens from `extract_claims()` (machine-extracted; AI cannot reword them).
- Action line ← `stat` from `build_reverse_section()` (`material` / `kinds` / `probe`).
- Reconciliation line ← hit count from `matches` (`sum(1 for m in matches if m)`); explicitly says "no match is not a lie".
- Ledger line ← `verify_chain()` (`ok_link/total`); reports the seq directly when the chain breaks.

## Verification
- Unit tests: 23 PASS / 0 FAIL (18 existing + 5 new).
- Real-session run: summary reported "6 actions (2 commands / 4 edits), plus 1 read-only"; the detail listed 6 material records with the same tool counts; chain continuous 1550/1550. (Session id and local paths omitted.)
- Hook output on a live session carried the four summary lines with no stderr.

## Boundaries (unchanged)
- The summary has no original-text hash; the AI can still omit or alter it. This is the ceiling of route 3A and this layer does not claim to fix it.
- A broken chain is reported in the summary too, not hidden.
- No verdict is rendered: a claim without a match is only counted; the user decides.

## Activation
Hooks are re-launched per event by the host, so no restart is needed; the next user message carries the new summary.

## Out of scope
No verdict on knowledge-only statements; route 3A evasion remains possible.

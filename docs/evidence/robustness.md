# Robustness: the attribution eval on inputs the rules were not built on

> Written by `cd backend && uv run python -m app.ai.eval.robustness` at 2026-12-05 05:59, commit `20c6ee3` (+ uncommitted changes if any). Rules adapter. Labels are the team's own (`expected.json`), mapped through each transform; the sets are new inputs, not new ground truth.

| Test set | What changed | Overall correct | Precision | Correct abstention | Recency baseline |
|---|---|---|---|---|---|
| seed 1 | organizers' generator, new seed | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| seed 7 | organizers' generator, new seed | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| seed 42 | organizers' generator, new seed | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| seed 1234 | organizers' generator, new seed | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| seed 99999 | organizers' generator, new seed | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| rename services | shipped fixtures, services | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| rename SHAs | shipped fixtures, shas | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| reverse lists | shipped fixtures, reverse | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| shift +5 weeks | shipped fixtures, times | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| all four | shipped fixtures, reverse, services, shas, times | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |
| seed 1 + all four | new seed and all four transforms | 27 / 27 = 1.00 | 23 / 23 = 1.00 | 4 / 4 = 1.00 | 17 / 27 = 0.63 |

## Failed cases

None.

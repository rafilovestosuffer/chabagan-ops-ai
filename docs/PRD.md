# PRD — <product name>

> One page only. Written by `/hack-plan` after the solution is chosen. Leader signs off. Later changes need the leader's OK.

## 1. Problem (from the official statement)
- Problem in one sentence:
- Mandatory requirements (quote the statement, one line each):
  - [ ] R1:
  - [ ] R2:
- Expected deliverables / submission method / deadline:
- Judging guidelines stated in the problem:

## 2. Hero user
- Who (specific: "Upazila health worker in Sunamganj", not "users"):
- Their most painful moment today:
- What they do today instead (the workaround we replace):

## 3. One-sentence solution
"<Product> helps <hero user> <do X> by <AI does Y>, so that <measurable outcome>."

## 4. Hero flow (max 5 steps, this is the demo)
1.
2.
3.
4.
5.

## 5. The AI moment
- What the AI does that a form + database cannot:
- Model/API + fallback:
- Output shown to the user (structured, with confidence / sources):
- How the user corrects or approves it (human in the loop):

## 6. The visual wow
- The one screen a judge will remember (map / live dashboard / before-after / agent steps):

## 7. Data
- Real or open data used (source + link):
- Seed/demo data (must look real, Bangladesh-relevant, no lorem ipsum):

## 8. Scope
| Must (CP2, 22:00) | Should (feature freeze, 02:00) | Could (only if ahead) | Won't (said out loud) |
|---|---|---|---|
| | | | |

## 9. Risks and fallbacks
| Risk | Fallback |
|---|---|
| Wi-Fi down | hotspot + cached AI responses for the demo path |
| AI API rate limit | provider fallback chain |
| | |

## 10. Rubric check (fill before building)
| Criterion (marks) | How we score it |
|---|---|
| Relevance (5) | every Must maps to a requirement R1..Rn |
| Functionality (20) | hero flow works end to end on real data |
| Implementation quality (15) | typed contract, clean modules, error handling, tests on the AI service |
| UI/UX (15) | |
| AI integration (15) | |
| Teamwork & time (10) | board + checkpoint plan + commits from all 4 |
| Innovation (5) | |

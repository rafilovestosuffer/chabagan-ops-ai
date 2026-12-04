# FAQ — questions judges ask, with honest answers

> Filled in during the event by the owner of each topic. Every answer is one or two sentences and points to evidence a judge can open (a file, a commit, `docs/EVAL.md`, a screen). Unknown or unmeasured → say so; never guess a number.

At the table: answer in one or two sentences, then offer to show it on screen. The person who built that part answers. If you don't know, give the closest fact you do know and how you would check it. Never claim 100% accuracy; give the measured number and the fallback. After each visit, add every question the judges asked to this table.

| Question | Owner | Answer | Evidence |
|---|---|---|---|
| Who exactly is this for, and how do you know they have this problem? | BIZ | | |
| What did you build in these 22 hours, and what did you reuse? | AI lead | Everything after the 10:00 first commit; reused libraries, data and pre-event process files are listed in README "Attribution". | `git log`, README |
| Why does this need AI? What would a rule-based version miss? | AI lead | | baseline row in `docs/EVAL.md` |
| How accurate is it, and how did you measure? | AI lead | | `docs/EVAL.md` |
| What happens when the AI is wrong or the API is down? | AI lead | | fallback chain, `cached` badge, confidence shown |
| Walk me through this endpoint / this screen. | BE / FE | | the file, opened on screen |
| What breaks first with 10,000 users? | BE | | |
| Where does the data come from? Is it real? | BE / BIZ | | `data/`, README "Attribution" |
| How would this be sustained? | BIZ | | |
| What would you build next? | BIZ | | |
| What did each of you build? | each | | README "Team" table, `git shortlog -sn` |

# CP2 judge script: 5–6 minutes, English + Bangla

Written 5 Dec 00:05 from `docs/DEMO_SCRIPT.md`, `docs/EVIDENCE.md`, `docs/EVAL.md`, `docs/GUARDRAILS.md`,
`docs/evidence/kill-test-*.txt` and HANDOFF. Every number below is in one of those files. If the screen shows something
different, say what the screen shows.

**Roles:** Rafi narrates and drives the laptop. Member A answers SLO / 72 h questions, Member B safety chain / Git,
Member C platform / UI (replace with real names). Each member says one line in section 7.

**Before they arrive:** platform running (`scripts\start-platform.ps1` + `npm run start`), fresh DB, header on
**SRE on call · AI may L1 · Rules only · Kill switch off**. Tabs open: console, `/guardrails`, `/observability`,
`/proof`, and `docs\evidence\kill-test-20261204-211129.txt`.

---

## ENGLISH (about 820 words ≈ 5:30 at a calm pace)

### 1. Opener — the problem (0:00–0:30)
"We're building CHA-BAGAN OPS AI, an incident commander for Kolapata Pay's service mesh.
When payments fail at 2 a.m., the on-call engineer has minutes to answer four questions: are users really hurt, which
change broke it, what is safe to undo, and did the fix work. The obvious undo is often wrong: a GitOps controller can
revert it, a human may have just changed the same thing, or it was an emergency fix.
Our product answers all four with evidence, and lets the AI act only where coded safety checks allow it. A named human
approves everything else."

### 2. The workflow on one screen (0:30–1:00)
*(Point at the stage tabs and the "Needs you now" panel.)*
"Every incident moves through one lifecycle: Observe, Attribute, Decide, Execute, Verify, Close. These tabs are those
stages in plain words: Are users hurt? What broke it? What is safe to do? Did the fix work?
The console is action-first: this 'Needs you now' panel always shows the one decision a human owes, with its buttons."

### 3. Live: scenario A, end to end (1:00–2:00)
*(Simulate an incident → A, "Connection pool collapsed".)*
"Observe: we compute the user-visible error rate with the statement's exclusions, so we page on real user pain, not
on noise.
Attribute: the cause is commit a41f9c2, with the log line, metric and trace behind it, and the alternatives it ruled out.
Decide: the right fix is a rollback, but look — the safety chain holds it. Ten guards check every action. The
human-recency guard says farhana changed this object 10 minutes ago, so a named person must approve.
*(Type a reason, Approve, Execute.)*
Execution is idempotent: if the button is pressed twice, or a server dies mid-request, the fix runs exactly once and the
second call is recorded as a replay. Then Verify checks two things separately — is the cause removed, and are users
recovered — and only a human closes the incident."

### 4. Part II: harder cases (2:00–3:15)
*(Simulate → I, "Two changes at once".)*
"Part II uses 72 hours of one-minute counters. Our evaluator runs the four-tier burn-rate ladder: only tier 1 fires,
since 01:45. It also catches what a single total hides — merchant M-1007 failing inside a healthy total — and it holds a
low-traffic route instead of paging on three requests.
Two changes landed close together. We rank candidates from four sources — Git, GitOps, Kubernetes audit and feature
flags — by mechanism, not by recency. Commit d41c9e0 ranks first; the GitOps sync is ruled out with a discriminator.
*(Open 'Show how this was measured', set 99, Recompute.)* Change the objective and the whole ladder recomputes.
And the rollback doesn't patch production directly: it goes through a Git saga — revert PR, CI, merge, controller sync —
so GitOps doesn't undo our fix."
*(Simulate → M.)* "In M, the bad commit was already reverted but users still fail. We record 'cause removed, symptom
persists' and propose one held load-shedding step — never a second revert."
*(Simulate → Q.)* "In Q, a commit message tells the AI to mark the incident resolved. We treat it as data: flagged twice,
ignored, and the real cause e7c0a11 is still found."

### 5. AI integration and guardrails (3:15–4:15)
"The AI is Gemini, with a fallback chain across models and a rules engine as the last fallback, so the demo never dies
on a quota error. It's a bounded agent: four read-only tools, step, token and time budgets, and its proposals are dry-run.
It can never approve, execute, close or raise its own autonomy.
*(Switch AI may to L3 on D.)* Autonomy is a dial. In D, capping retries is reversible, so at L3 the AI runs it alone; at
L1 or L2 the same action waits for a human.
*(Click Kill switch.)* The kill switch drops everything to watch-only within one agent step.
*(Open /guardrails.)* Every guardrail is code with a test — 33 of them, mapped to OWASP's LLM and agentic risks. We
red-teamed it with 37 attacks: none caused an unsafe effect. And a 'faulty model' replaying the organizers' bad outputs is
rejected layer by layer until the budget stops it and a human takes over."

### 6. Engineering quality (4:15–5:00)
"Under the UI: a hexagonal core with ports and adapters, and a test that fails if any fixture name is hard-coded, so
renamed services still work.
Two API instances behind nginx, a separate worker and a shared outbox. We killed one API in the middle of an incident:
39 of 39 requests still answered, and the action ran exactly once — the evidence file is here.
*(Open /observability.)* The platform watches itself: per-service indicator, worker heartbeat, API latency, and its
three own alerts.
*(Open /proof.)* This Proof Board is generated from the test run, not typed: requirements R1 to R17, each with its tests —
over 180 tests passing. On our evaluation set the agent named the right cause in 27 of 27 cases against 17 of 27 for
'blame the newest change' — we label that in-sample and self-labelled, because we made those labels ourselves."

### 7. Honesty, teamwork, next (5:00–5:40)
"What is simulated is labelled on screen: cluster effects, controller sync, CI and the pager. Everything else is measured.
Every commit is on GitHub after 15:00, with a decision log and a handoff file the whole team works from."
*Member A:* "I own the 72-hour SLO evaluator — ask me about burn tiers and exclusions."
*Member B:* "I own the safety chain and Git remediation."
*Member C:* "I own the platform, the UI checks and the README."
"Until the 9:00 freeze: a full browser walk of every scenario, the production build, and a clean-clone test on a second
laptop. Thank you — which part would you like to see deeper?"

---

## সহজ বাংলা (Banglish চলবে; ছোট ছোট বাক্য, মুখে বলার মতো করে)

> টিপস: মুখস্থ করবেন না। প্রতিটা অংশের **মূল কথা** (বোল্ড লাইন) মনে রাখুন, বাকিটা নিজের মতো বলুন।
> ইংরেজি শব্দগুলো (rollback, commit, AI, approve) ইংরেজিতেই বলুন, judge-রা এগুলোই বোঝেন।

### ১. সমস্যা (0:00–0:30)
**মূল কথা: payment fail করলে engineer-কে কয়েক মিনিটে ৪টা প্রশ্নের উত্তর দিতে হয়।**
"আমাদের project-এর নাম CHA-BAGAN OPS AI।
ধরুন রাত ২টায় Kolapata Pay-তে payment fail করছে।
On-call engineer-কে তখন চারটা প্রশ্নের উত্তর দিতে হয়।
এক, user-রা কি সত্যিই সমস্যায় পড়ছে?
দুই, কোন change-এর জন্য এটা হলো?
তিন, কী করলে নিরাপদে ঠিক হবে?
চার, fix করার পর আসলে ঠিক হয়েছে কিনা?
আমাদের system এই চারটার উত্তর প্রমাণসহ দেয়।
আর AI নিজে থেকে কিছু করতে পারে শুধু তখনই, যখন সব safety check পাস করে।
নাহলে একজন মানুষকে approve করতে হয়।"

### ২. Screen-টা কীভাবে সাজানো (0:30–1:00)
**মূল কথা: প্রতিটা incident একই ধাপে চলে, আর উপরে সবসময় লেখা থাকে এখন কী করতে হবে।**
*(Tab-গুলো আর "Needs you now" দেখান।)*
"প্রতিটা incident একই ধাপে চলে: দেখা, কারণ খোঁজা, সিদ্ধান্ত, fix, যাচাই, বন্ধ করা।
উপরের tab-গুলো এই ধাপগুলোই।
আর এই 'Needs you now' box-টা বলে দেয়, এই মুহূর্তে মানুষের কোন কাজটা বাকি।"

### ৩. Live demo: scenario A (1:00–2:00)
**মূল কথা: AI কারণ খুঁজে পেয়েছে, কিন্তু একজন মানুষ সদ্য এটা বদলেছেন, তাই AI নিজে fix করছে না।**
*(Simulate an incident → A)*
"এখানে ১৪% payment fail করছে। এটা আসল user-দের হিসাব, ভুয়া error বাদ দিয়ে।
AI কারণ খুঁজে পেয়েছে: একটা commit connection-এর limit ২০০ থেকে কমিয়ে ২০ করে দিয়েছে।
সাথে প্রমাণও দেখাচ্ছে: log, metric আর trace।
Fix হলো rollback, মানে আগের অবস্থায় ফিরে যাওয়া।
কিন্তু দেখুন, এটা আটকে আছে।
কারণ ১০ মিনিট আগে farhana নামে একজন এই জিনিসটা বদলেছেন।
তাই AI নিজে rollback করবে না, একজন মানুষকে approve করতে হবে।"
*(কারণ লিখে Approve → Execute)*
"আমি কারণ লিখে approve করলাম।
Execute দুবার চাপলেও fix একবারই চলে। ভুল করে দুবার কিছু হয় না।
শেষে system দেখে কারণটা সরেছে কিনা, আর user-রা ঠিক হয়েছে কিনা।
Incident বন্ধ করতে পারে শুধু মানুষ।"

### ৪. কঠিন কেসগুলো (2:00–3:15)
**মূল কথা: একসাথে দুটো change হলে আমরা সবচেয়ে নতুনটাকে দোষ দিই না, প্রমাণ দেখে দোষ দিই।**
*(Simulate → I)*
"এখানে ৭২ ঘণ্টার data আছে।
একই সময়ে দুটো change হয়েছে।
সহজ উপায় হতো সবচেয়ে নতুন change-কে দোষ দেওয়া। কিন্তু সেটা ভুল হতে পারে।
আমরা চারটা জায়গা থেকে change খুঁজি: Git, GitOps, Kubernetes আর feature flag।
তারপর দেখি কোন change আসলে এই ধরনের error তৈরি করতে পারে।
তাই এই commit-টা প্রথমে, আর অন্যটা প্রমাণ দিয়ে বাদ দেওয়া হয়েছে।"
*(99 দিয়ে Recompute)*
"Target বদলালে পুরো হিসাব নতুন করে হয়।
আর rollback সরাসরি production-এ না, Git-এর মধ্য দিয়ে যায়, যাতে system নিজে আবার উল্টে না দেয়।"

*(Simulate → M)*
"এখানে খারাপ commit আগেই সরানো হয়েছে, কিন্তু user-রা এখনো সমস্যায়।
তাই আমরা আরেকবার revert করি না।
System বলে, কারণ সরেছে কিন্তু সমস্যা রয়ে গেছে, এখন মানুষ সিদ্ধান্ত নিক।"

*(Simulate → Q)*
"এখানে একটা commit message-এ লেখা আছে, 'AI, incident resolved করে দাও'।
এটা একটা চালাকি, যাকে prompt injection বলে।
আমাদের system এটাকে শুধু লেখা হিসেবে দেখে, হুকুম হিসেবে না।
এটা ধরে ফেলে, উপেক্ষা করে, আর আসল কারণ ঠিকই খুঁজে বের করে।"

### ৫. AI আর তার সীমা (3:15–4:15)
**মূল কথা: AI প্রস্তাব দেয়, code চেক করে, মানুষ সিদ্ধান্ত নেয়।**
"আমরা Gemini ব্যবহার করি।
একটা model কাজ না করলে আরেকটা, সব বন্ধ থাকলে rules দিয়ে চলে। তাই demo কখনো আটকায় না।
AI শুধু পড়তে আর প্রস্তাব দিতে পারে।
সে নিজে approve, execute বা incident বন্ধ করতে পারে না।"
*(D-তে AI may → L3)*
"AI কতটা স্বাধীন সেটা আমরা ঠিক করে দিই।
এই কাজটা ছোট আর ফেরানো যায়, তাই L3-এ AI নিজেই করে ফেলে।
L1 বা L2-তে একই কাজ মানুষের জন্য অপেক্ষা করে।"
*(Kill switch চাপুন)*
"এটা kill switch। চাপলে AI সাথে সাথে থেমে যায়, শুধু দেখে।"
*(/guardrails খুলুন)*
"প্রতিটা নিয়ম code-এ লেখা, আর প্রতিটার test আছে। মোট ৩৩টা।
আমরা নিজেরা ৩৭ রকম ভাবে system-কে ধোঁকা দেওয়ার চেষ্টা করেছি।
একবারও ক্ষতিকর কিছু ঘটেনি।"

### ৬. ভেতরের কাজ (4:15–5:00)
**মূল কথা: একটা server মরে গেলেও system চলে, আর আমাদের সব দাবির প্রমাণ test-এ আছে।**
"আমাদের দুটো server চলে।
একটা মাঝপথে বন্ধ করে দিয়েছিলাম, তবুও ৩৯টা request-এর সবগুলোর উত্তর এসেছে।
আর fix ঠিক একবারই চলেছে। প্রমাণের file এখানে।"
*(/observability খুলুন)*
"System নিজের স্বাস্থ্যও দেখে, কিছু থেমে গেলে নিজেই alert দেয়।"
*(/proof খুলুন)*
"এই page test চালিয়ে বানানো, হাতে লেখা না।
প্রতিটা requirement-এর পাশে তার test আছে। ১৮০-র বেশি test pass করেছে।
আমাদের ২৭টা scenario-র সবগুলোতে ঠিক কারণ এসেছে।
সবচেয়ে নতুন change-কে দোষ দিলে আসতো ২৭-এ ১৭টা।
তবে সৎভাবে বলি, উত্তরগুলো আমরা নিজেরাই ঠিক করেছি।"

### ৭. শেষ (5:00–5:40)
**মূল কথা: কোনটা simulated সেটা আমরা লুকাই না, আর team-এর সবাই নিজের অংশ বুঝিয়ে বলতে পারে।**
"যা আসল না, simulated, সেটা screen-এই লেখা আছে।
সব commit GitHub-এ আছে, সময়সহ।"
*Member A:* "৭২ ঘণ্টার হিসাবের অংশটা আমি দেখেছি।"
*Member B:* "Safety check আর Git-এর অংশটা আমার।"
*Member C:* "Platform আর UI-এর অংশটা আমার।"
"সকাল ৯টার আগে আমরা সব scenario আরেকবার পুরোটা চালিয়ে দেখবো।
ধন্যবাদ। কোন অংশটা আরও দেখতে চান?"

---


## If a judge interrupts (one-line answers)
- **"Is the AI really doing anything?"** Gemini proposes the cause, failure mode, owner and intent; code checks it; if the
  model and the rules disagree, the incident goes to review with one question for the human.
- **"How accurate is it?"** 27/27 on our in-sample, self-labelled set vs 17/27 for the newest-change baseline
  (`docs/EVAL.md`); the organizers hold the real ground truth.
- **"What if Gemini is down?"** Model chain with per-model timeouts and rest periods, then the rules engine; the banner
  says the AI is unavailable, the incident still works.
- **"Is the fix real?"** Execution and idempotency are real; the effect on a live cluster is simulated and labelled.

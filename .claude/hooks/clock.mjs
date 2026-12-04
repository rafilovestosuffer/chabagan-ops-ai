// UserPromptSubmit hook: adds one line with the current Dhaka time and the next event deadline to every prompt,
// so each agent knows how much time is left without being told. Plain stdout from this hook goes into the agent's context.
// Test with another time: CLOCK_NOW=2026-12-05T02:30:00+06:00 node .claude/hooks/clock.mjs
const EVENTS = [
  ["2026-12-04T10:00:00+06:00", "problem statement revealed (docs/planning/SOLVE.md)"],
  ["2026-12-04T10:20:00+06:00", "statement understood, research lanes start (target)"],
  ["2026-12-04T11:15:00+06:00", "problem research done (target)"],
  ["2026-12-04T11:40:00+06:00", "problem brief locked (target)"],
  ["2026-12-04T12:40:00+06:00", "solution chosen (target)"],
  ["2026-12-04T13:10:00+06:00", "plan, contract and issues ready, build starts (target)"],
  ["2026-12-04T16:00:00+06:00", "Checkpoint 1 (understanding, planning, initial development)"],
  ["2026-12-04T22:00:00+06:00", "Checkpoint 2 (core functionality)"],
  ["2026-12-05T08:55:00+06:00", "tag `freeze` on main"],
  ["2026-12-05T09:00:00+06:00", "code freeze (no feature freeze before it; Rafi, 4 Dec 23:40)"],
].map(([at, what]) => [new Date(at), what]);

const now = process.env.CLOCK_NOW ? new Date(process.env.CLOCK_NOW) : new Date();
const fmt = (d) =>
  new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Dhaka", weekday: "short", day: "numeric", month: "short",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(d);
const until = (d) => {
  const min = Math.round((d - now) / 60000);
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
};

const next = EVENTS.find(([at]) => at > now);
let line = `Clock: ${fmt(now)} (Asia/Dhaka).`;
if (next) line += ` Next: ${next[1]} at ${fmt(next[0])}, in ${until(next[0])}.`;
else line += " Code freeze has passed: no more changes to main.";
console.log(line);

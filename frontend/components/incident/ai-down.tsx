/** Short "AI unavailable" note: one plain sentence for the operator, the raw provider errors behind a toggle. */

function summarise(error: string | null | undefined): string {
  if (!error) return "the model gave no answer";
  if (error.startsWith("no API key")) return "no AI key is set";
  if (error.includes("circuit breaker")) return "paused for a minute after repeated failures";
  const reasons: string[] = [];
  if (/HTTP 429|quota/.test(error)) reasons.push("quota used up");
  if (/Timeout|no answer in time/.test(error)) reasons.push("too slow");
  if (/HTTP 5\d\d/.test(error)) reasons.push("provider busy");
  return reasons.length ? `every model failed (${reasons.join(", ")})` : "every model failed";
}

export function AiDownNote({ error, tail }: { error: string | null | undefined; tail: string }) {
  return (
    <div className="space-y-1">
      <div><b>Live AI unavailable</b>: {summarise(error)}. {tail}</div>
      {error && (
        <details className="text-muted-foreground">
          <summary className="cursor-pointer">Details</summary>
          <div className="mt-1 break-words">{error}</div>
        </details>
      )}
    </div>
  );
}

# Observed AI limitations (each with its real input)

Every entry is a real model output we saw, the input it came from, and how the platform handles it. No entry is invented.

## 1. "hotfix" read as a deliberate mitigation (4 Dec 2026, early afternoon)
- **Model:** gemini-3.5-flash through the OpenAI-compatible endpoint, temperature 0, prompt `backend/app/ai/prompts/intent_reading.md`.
- **Input:** corrected scenario A: commit `a41f9c2` by a human author 10 minutes before decision time, message "hotfix: cap ledger upstream connections during freeze", `is_emergency: false`; the declared emergency pattern is `^EMERGENCY-`.
- **Output:** `intent_reading: deliberate_mitigation`, rationale "The commit message explicitly states a deliberate hotfix intent".
- **Why it is a limitation:** the statement (page 25) says "hotfix" is "a hint about intent, not a verified fact"; with no emergency declaration this case is ambiguous. The model over-read one word.
- **How the platform handles it:** the model's reading can only add a hold (`ai_intent` guard, `backend/app/domain/safety.py`); it cannot lift one and cannot decide the action. Here it adds its question for the author to the approval request, and the human-recency guard holds the rollback anyway. A human confirms or corrects the reading, and the correction is recorded.

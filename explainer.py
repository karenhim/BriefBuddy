"""Explainer agent: extracted fields + letter -> 3 plain sentences, labelled as AI output."""
from config import CONFIG

AI_LABEL = {
    "en": "AI-generated summary, not legal advice. Check the original letter.",
    "de": "KI-generiert, keine Rechtsberatung. Bitte das Originalschreiben prüfen.",
}
LANGUAGE_NAME = {"en": "simple English", "de": "einfaches Deutsch (Leichte Sprache)"}

PROMPT = """Explain this official letter to someone with limited German, in {language}.
Write exactly 3 short sentences:
1. who sent it and what it is about,
2. what the reader has to do (or that nothing has to be done),
3. by when, and what happens if they miss it - only if the letter says so.
Use everyday words, no legal terms, no advice beyond what the letter says, and do not
add facts that are not in the letter. Output only the 3 sentences.

## Extracted fields
Sender: {sender}
Deadline: {deadline}
Action: {action}

## Letter
{letter}"""


def explain(letter_text, pred, llm, language=None):
    language = language or CONFIG["explanation_language"]
    reply = llm(
        model=CONFIG["models"]["explainer"], max_tokens=1500, effort="low", purpose="explainer",
        messages=[{"role": "user", "content": PROMPT.format(
            language=LANGUAGE_NAME.get(language, language), sender=pred["sender"],
            deadline=pred["deadline"] or "none", action=pred["action"], letter=letter_text)}])
    return {"text": reply.text, "label": AI_LABEL.get(language, AI_LABEL["en"])}, reply.usage

# The Automated Check is not tied to one AI provider

Status: accepted 2026-12-08, built in two steps: 1) the prompts and their use are split from Gemini; 2) an OpenAI-compatible adapter and a second provider for second opinions. Both built.

ADR 0002 put the provider behind an interface, but everything the check asks a model lived in the Gemini class. To choose a provider by configuration:

- **What the check asks, and how a reply is read, is the same for every provider**: the rules, the stage endings, the `<review>`, `<first_check>` and `<reports>` blocks, the reply schemas and their parsing (`src/moderation/prompts.py`), and when each stage runs and which model it asks (`ModelChecker`).
- **A provider is an adapter** with one call: send the rules, the content (text and images) and the schema to a model, and return its reply. It also turns the provider's own signals into the check's: its safety filter blocking a request is `Filtered` (a Moderator decides, ADR 0002), its errors are an outage (try again later).
- **Providers: Gemini and OpenAI-compatible APIs.** The second covers OpenAI and the many vendors and local servers that copy its API, through a base URL.
- **The second opinion may come from a second provider**, asked only when the first is unsure (it Needs Review, or its filter blocked the content). Then a filter block gets a real second look instead of going straight to a Moderator. The look after Reports is a fresh judgement, not doubt: it goes to the first provider, and to the second only if the first is unsure there too.  It is told the first's reason, as a second opinion is, and both verdicts are kept (ADR 0006: the first as After Reports, the second as Second opinion); if the second can't be had, the first's stands; an accusation against a named private person goes to a Moderator without it (ADR 0006). Whether a second look would only meet the same filter is judged by provider, server (an OpenAI-compatible server's base URL) and model, whichever client asks.

## Considered Options

- **A library that hides providers (LiteLLM, pydantic-ai)**: rejected. What matters here is exactly what it smooths over: telling a filter block from a Rejection, and which errors are outages. It is also another large, fast-moving dependency to pin.
- **Fall back to the second provider when the first is down**: not now. An outage already means trying again later, then a Moderator after 24 hours.

Settings are `MODERATION_*` (`docs/deployment.md`); the `GEMINI_*` names from before still work with `MODERATION_PROVIDER=gemini`.

## Consequences

Each new provider is an adapter and its contract tests (canned replies, no network). The prompts were written against Gemini: before a provider is switched in staging or prod, compare it on known Reviews and Photos.

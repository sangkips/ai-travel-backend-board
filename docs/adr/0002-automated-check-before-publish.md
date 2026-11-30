# Every Review and Photo passes an Automated Check before publishing

User-submitted Reviews and Photos start Pending (visible only to their author) and become public only once an AI-powered Automated Check approves them; uncertain cases go to a Moderator, and if the check is unavailable content stays Pending and is retried rather than published unchecked. We chose pre-publish over publish-then-screen because a photo app would otherwise briefly show explicit or abusive images to everyone. Only Approved Reviews affect ratings, Safety Labels, notifications, and live alerts, so spam can never flip a Place to "Avoid".

The check must never reject honest negative experiences: a report of being robbed outside a camp is exactly what the product exists for.

## Consequences

The AI provider sits behind a provider-neutral interface and is chosen by configuration. Gemini's free tier is used for dev/staging only; its free-tier inputs may be used for training, so production must use a paid tier or a provider that does not train on submitted content before real users' photos are sent to it.

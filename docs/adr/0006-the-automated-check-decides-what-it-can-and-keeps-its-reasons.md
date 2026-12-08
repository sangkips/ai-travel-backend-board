# The Automated Check decides what it can, and keeps its reasons for Moderators

Status: accepted 2026-12-07, built in four steps (web/PLAN.md, "AI moderation"), all built.

Moderators are few, and everything waiting for one stays hidden (ADR 0002, ADR 0005). We therefore let the Automated Check take a second, closer look before anything reaches a person:

- **Second opinion.** When the first check Needs Review (unsure, or the provider's own safety filter blocked it), the check runs again, asked for a firm verdict and told what the first one said. Only what it still can't decide goes to the Moderator Queue.
- **After Reports.** When three Reports hide a Review or Photo, the check looks again with the Report reasons. It may Reject it (the author is told why), restore it, or leave it for a Moderator. It may restore an item **once**: if it is Reported again, it goes to a Moderator, so brigading can't make it flap up and down or run up AI calls.
- **Every Check Verdict that isn't a plain first-pass approval is kept** (also when the check gives up after 24 hours, with that as its reason): each Reject and Needs Review, and every verdict of a second opinion or a look after Reports, approvals included, with its reason. The Moderator Queue shows them, so a Moderator sees why the check decided as it did.
- **Moderators can overturn a Rejection by the Automated Check** within 30 days. A Rejected Photo's cleaned copy (location and camera details already removed) is kept privately for those 30 days so it can be published, then deleted. When the check Rejects a Review, its Approved Photos are kept the same way and come back if the Review's Rejection is overturned; its Photos still Pending or waiting for a Moderator are not, since nobody had decided on them (their author can add them again). A Photo can't be overturned while its Review is Rejected, nor if that would take its Review past 10 Photos. Rejections by a Moderator, and those made before this was built, can't be overturned.

People still decide what the check can't, and what it gave up on after 24 hours: we never publish unchecked content (ADR 0002). Accusations against a named private person always go to a Moderator: the check says so with a flag of its own (`accuses_named_person`), not just in its reason, and the code never approves flagged text, nor asks a second opinion about it. When the provider's own safety filter blocked the first check and the same model would look again, there is no second opinion either: the filter would block it again. The look after Reports is taken by the first model, and the second-opinion model looks too only if the first is unsure (ADR 0007); a Review with no text gets none (there is nothing to read), and if the look can't be had (an outage, its job lost, the Photo's files unreadable) it is not retried: the item is already in the Moderator Queue.

## Considered Options

- **No Moderators: the check's word is final**: rejected. It makes mistakes, some calls (accusations, defamation) carry legal risk, and someone must be able to overturn it.
- **Publish after 24 hours if the check is down**: rejected, it publishes unchecked Photos.
- **Store every verdict, plain approvals too**: rejected for now; that is a row per Review and Photo for little a Moderator would act on.
- **The check may restore Reported content every time**: rejected, see brigading above.

## Consequences

Content the first pass can't decide costs a second AI call; Reported content costs one more (two if the first model is unsure). The second opinion may use a stronger model, or another provider (`MODERATION_SECOND_OPINION_*`, ADR 0007). Rejected Photos' cleaned files now stay under `hidden/` for 30 days instead of being deleted at once; the incoming bucket's lifecycle rule must still cover only `incoming/` (docs/deployment.md).

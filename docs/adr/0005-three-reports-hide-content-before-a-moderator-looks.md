# Three Reports hide content before a Moderator looks

When three different users Report a public Review or Photo, it is taken down at once: it Needs Review, it stops counting toward the Place's ratings and Safety Label, and a Photo's files move out of the public bucket. A Moderator then restores or rejects it. We chose hide-first because the harm we most fear (abusive or explicit content, someone's phone number or face) does its damage while it is visible, and Moderators are few; waiting for one would leave it up for hours.

The cost is that three accounts can take down an honest negative Review, which is exactly what ADR 0002 says must survive. Restoring it is one Moderator action, restoring also settles the old Reports (it takes three new ones to hide it again), and a restored Review doesn't re-notify its Place's Discoverer. Reports are one per user per item and authors can't report themselves, so a single angry Place owner can't do it alone.

## Considered Options

- **Report only queues it; stays visible until a Moderator acts**: rejected, harmful content stays up while the queue waits.
- **Hidden flag that keeps the Review counting**: rejected, an abusive Review would keep moving the Safety Label while hidden.
- **Weight Reports by reporter reputation**: deferred; reputation isn't trustworthy yet.

## Consequences

Hidden Photos keep their cleaned files privately under `hidden/` in the incoming bucket, so a restore needs no re-processing; that bucket's lifecycle rule must cover only `incoming/` (docs/deployment.md). If Report brigading appears, the threshold (`HIDE_AT_REPORTS`) or per-account limits are the levers. Until slice 6b, hiding or rejecting a Review does not touch its Photos: their public files stay up (the gap ADR 0004 records).

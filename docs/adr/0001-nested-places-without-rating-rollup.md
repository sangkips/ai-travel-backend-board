# Places nest, but ratings never roll up

A Place may sit inside a Parent Place (Buffalo Camp inside Maasai Mara National Reserve), to any depth, and the parent is itself a reviewable Place. We deliberately do **not** aggregate a Child Place's ratings, Safety Label, or Photos into its parent: each Place is judged only by Reviews written about it. Rolling up would let one badly-run hotel turn a whole reserve "Caution", and would mix two different questions ("is this camp safe?" vs "is the reserve safe?"). Instead, a parent shows a summary of its children (e.g. "12 places inside: 9 Safe, 2 Caution, 1 Unrated").

## Considered Options

- **Flat places with free-text area names**: rejected, as it gives no way to browse or search "inside the Mara".
- **Separate Area concept (not reviewable)**: rejected, because reserves and parks have their own safety and value worth rating.
- **Weighted roll-up of child ratings**: rejected for the reason above.

## Consequences

Large Places get an optional Boundary, set only by Moderators, so a pin dropped inside it can be suggested as a Child Place. Duplicate detection also matches similarly-named Places under the same Parent Place regardless of distance, since pins inside large reserves are imprecise.

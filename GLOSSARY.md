# SafeTrail

A map of tourist destinations where visitors share photos and rate what a place is really like, with safety as the headline signal.

## Places

**Place**:
Anywhere tourists go that can be reviewed in its own right, from a single camp to a whole national reserve. Towns and cities are not Places; they are descriptive attributes of a Place.
_Avoid_: Destination, location, POI, spot

**Parent Place**:
The Place another Place sits inside, e.g. Maasai Mara National Reserve is the Parent Place of Buffalo Camp. Nesting may go several levels deep.
_Avoid_: Region, zone, area

**Child Place**:
A Place that sits inside a Parent Place. Its ratings are its own and never roll up into the parent's.
_Avoid_: Sub-place, sub-location

**Boundary**:
The outline of a large Place on the map, set by a Moderator. A new Place dropped inside a Boundary is suggested as that Place's child (innermost Boundary first); the user decides, nothing is assigned automatically.
_Avoid_: Polygon, perimeter, geofence

**Place Kind**:
What sort of Place it is: Park/Reserve, Camp/Lodge, Hotel, Restaurant, Beach, Attraction, Market, Viewpoint, or Other. Distinct from Tourism Type.
_Avoid_: Category, type

**Discoverer**:
The user who first added a Place to the map.
_Avoid_: Creator, owner

**Possible Duplicate**:
An existing Place, similarly named and either nearby or under the same Parent Place, offered to a user before they add what may be the same Place again.
_Avoid_: Conflict, match

**Safety Label**:
The traffic-light verdict on a Place (Safe, Caution, Avoid, or Unrated) derived solely from recent Safety ratings, counting only each user's latest Review. A Place is Unrated until it has enough Safety ratings to judge.
_Avoid_: Status, security level

## Reviews

**Review**:
A user's account of having visited a Place: their Aspect Ratings, optional text, Photos, and the date they visited. A Review is the only record of a visit. It is signed with its author's first name and last initial ("Amina O."), never their full name.
_Avoid_: Visit, check-in, rating, post

**Aspect**:
One fixed dimension a Place can be rated on: Safety, Food, Cleanliness, Value, Accessibility, or Transport. Safety is mandatory on every Review; the rest are optional.
_Avoid_: Category, criterion, dimension

**Aspect Rating**:
A 1–5 score for a single Aspect within a Review. Every rating counts equally, whatever the reviewer's role or votes. For each Aspect, only a user's latest rating of it counts, and the same freshness and minimum-ratings rules as the Safety Label apply.
_Avoid_: Score, stars

**Vote**:
A user's judgement that a Review is helpful or unhelpful. Votes rank Reviews; they never change a Place's ratings.
_Avoid_: Like, rating

**Tourism Type**:
The kind of experience a reviewer says a Place offers (Adventure, Cultural, Nightlife, Family, Nature, Relaxation).
_Avoid_: Category, tag

**Reviewer Role**:
The reviewer's role (Tourist, Tour Guide, Driver) as it was when the Review was written.
_Avoid_: Current role, user type

## Photos

**Photo**:
An image a reviewer took at a Place, attached to their Review and shown in the Place's gallery. Up to 10 per Review (Rejected ones don't count). It is published only with its location and camera details removed, and only when both it and its Review are Approved: its files are public only while its Review is, and a Rejected Review's Photos are Rejected with it.
_Avoid_: Image, media, picture, upload

**Gallery**:
A Place's public Photos, newest first.
_Avoid_: Album, media

**Cover Photo**:
The one Photo shown for a Place: the one a Moderator chose, while it is visible; otherwise from its highest-voted Review, the newest on ties.
_Avoid_: Thumbnail, hero image

## Moderation

**Moderation Status**:
Where a Review or Photo stands in moderation: Pending (only its author can see it), Approved (public), Rejected (hidden, author told why), or Needs Review (held for a Moderator). Nothing is public until Approved.
_Avoid_: Visibility, state

**Automated Check**:
The AI screening every new Review and Photo goes through before it can be Approved. It rejects abusive, explicit, spam, or contact-detail content, never honest negative experiences.
_Avoid_: Filter, scan, AI review

**Check Verdict**:
One decision of the Automated Check on a Review or Photo (Approved, Rejected or Needs Review) with its reason, at one stage: when posted, as a second opinion, or after Reports. Every one that isn't a plain approval when posted is kept (including the check giving up after 24 hours), and the Moderator Queue shows them.
_Avoid_: AI log, flag reason

**Report**:
A user's flag, with a reason (spam, abusive, explicit, personal info, other), that a public Review or Photo is inappropriate. Authors can't report their own, and each user reports an item once. Three open Reports from different users hide it (it Needs Review); the Automated Check then looks again, told their reasons, and may restore it (only once per item), Reject it, or leave it for a Moderator. A decision settles them, so hiding it again takes three new ones.
_Avoid_: Flag, complaint

**Moderator Queue**:
Everything that Needs Review, oldest first: content hidden by Reports, and content the Automated Check couldn't decide or gave up on. Beside it, what the Automated Check Rejected in the last 30 days, which a Moderator may overturn (Approve publishes it; Photos Rejected only with their Review come back with it). Only Moderators see it.
_Avoid_: Inbox, review queue

**Moderator**:
A user with permission to decide what Needs Review: approve (or restore) it, or reject it with a reason its author is told. A permission, not a Reviewer Role, granted only by an operator command.
_Avoid_: Admin

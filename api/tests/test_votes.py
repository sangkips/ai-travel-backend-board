"""Votes: each user's Vote on a Review counts once, however often it is cast."""

import httpx

from tests.gql import create_place, data, review, sign_up


async def _vote(client: httpx.AsyncClient, token: str, review_id: str, is_upvote: bool) -> dict:
    flag = "true" if is_upvote else "false"
    d = await data(
        client,
        f'mutation {{ voteReview(data: {{reviewId: "{review_id}", isUpvote: {flag}}})'
        " { upvoteCount downvoteCount } }",
        token=token,
    )
    return d["voteReview"]


async def _counts(client: httpx.AsyncClient, place_id: str) -> dict:
    d = await data(client, f'{{ placeReviews(placeId: "{place_id}") {{ upvoteCount downvoteCount }} }}')
    return d["placeReviews"][0]


async def test_casting_the_same_vote_again_counts_it_once(client: httpx.AsyncClient):
    place_id = await create_place(client, await sign_up(client))
    review_id = await review(client, await sign_up(client), place_id, safety=4)  # no text: Approved at once
    voter = await sign_up(client)

    await _vote(client, voter, review_id, is_upvote=True)
    again = await _vote(client, voter, review_id, is_upvote=True)

    assert again == {"upvoteCount": 1, "downvoteCount": 0}
    assert await _counts(client, place_id) == {"upvoteCount": 1, "downvoteCount": 0}


async def test_changing_your_vote_moves_it(client: httpx.AsyncClient):
    # Regression guard (mutation-verified): a changed Vote leaves the old count.
    place_id = await create_place(client, await sign_up(client))
    review_id = await review(client, await sign_up(client), place_id, safety=4)
    voter = await sign_up(client)

    await _vote(client, voter, review_id, is_upvote=True)
    await _vote(client, voter, review_id, is_upvote=False)

    assert await _counts(client, place_id) == {"upvoteCount": 0, "downvoteCount": 1}

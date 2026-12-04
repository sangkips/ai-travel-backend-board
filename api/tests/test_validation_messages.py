"""Invalid input gets the plain reason back, never a validation dump or the values that were sent."""

import uuid

import httpx

from tests.gql import gql, sign_up


async def test_a_short_password_gets_the_plain_reason_and_is_not_echoed(client: httpx.AsyncClient):
    password = "zx0011"

    body = await gql(
        client,
        f'mutation {{ signUp(data: {{name: "Mo", email: "mo_{uuid.uuid4().hex[:8]}@example.com", role: TOURIST,'
        f' password: "{password}"}}) {{ accessToken }} }}',
    )

    assert [e["message"] for e in body["errors"]] == ["Password must be at least 8 characters"]
    assert password not in str(body)


async def test_a_built_in_range_check_names_the_field(client: httpx.AsyncClient):
    from tests.gql import create_place

    token = await sign_up(client)
    place_id = await create_place(client, token)

    body = await gql(
        client,
        f'mutation {{ createReview(data: {{placeId: "{place_id}", safetyScore: 9, tourismType: NATURE}}) {{ id }} }}',
        token=token,
    )

    assert [e["message"] for e in body["errors"]] == ["Safety score: Input should be less than or equal to 5"]


async def test_other_mutations_get_plain_reasons_too(client: httpx.AsyncClient):
    # Regression guard (mutation-verified): every resolver reports errors through the same helper.
    body = await gql(
        client,
        'mutation { createPlace(data: {name: "Edge", lat: 95, lng: 35.1, kind: OTHER}) { id } }',
        token=await sign_up(client),
    )

    assert [e["message"] for e in body["errors"]] == ["Latitude must be between -90 and 90"]


async def test_a_rejected_password_is_not_written_to_the_server_logs(client: httpx.AsyncClient, caplog):
    import logging
    import traceback

    password = "qq77aa1"
    with caplog.at_level(logging.DEBUG):
        # As the web app sends it: the password as a variable, not in the query text.
        await client.post(
            "/graphql",
            json={
                "query": "mutation SignUp($data: SignUpInput!) { signUp(data: $data) { accessToken } }",
                "variables": {
                    "data": {
                        "name": "Mo",
                        "email": f"mo_{uuid.uuid4().hex[:8]}@example.com",
                        "role": "TOURIST",
                        "password": password,
                    }
                },
            },
        )

    logged = "\n".join(
        record.getMessage() + ("".join(traceback.format_exception(*record.exc_info)) if record.exc_info else "")
        for record in caplog.records
    )
    assert password not in logged


async def test_rest_sign_up_does_not_echo_a_rejected_password(client: httpx.AsyncClient):
    password = "rr55bb2"

    resp = await client.post(
        "/api/v1/auth/signup",
        json={"name": "Mo", "email": f"mo_{uuid.uuid4().hex[:8]}@example.com", "role": "TOURIST", "password": password},
    )

    assert resp.status_code == 422
    assert password not in resp.text
    assert "Password must be at least 8 characters" in resp.text


async def test_several_problems_are_listed_separately(client: httpx.AsyncClient):
    body = await gql(
        client,
        'mutation { createPlace(data: {name: "Edge", lat: 95, lng: 200, kind: OTHER}) { id } }',
        token=await sign_up(client),
    )

    assert [e["message"] for e in body["errors"]] == [
        "Latitude must be between -90 and 90; Longitude must be between -180 and 180"
    ]

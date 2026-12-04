"""api/schema.graphql is the contract the web and Android clients generate their types from."""

from pathlib import Path

from src.graphql.schema import schema

COMMITTED = Path(__file__).parent.parent / "schema.graphql"


def test_the_committed_schema_matches_the_api():
    assert COMMITTED.exists(), "api/schema.graphql is missing: run `make api-schema` and commit it"
    assert COMMITTED.read_text() == schema.as_str() + "\n", (
        "api/schema.graphql is out of date: run `make api-schema` and commit it"
    )

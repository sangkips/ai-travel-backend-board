"""Print the GraphQL schema clients generate their types from: ``make api-schema`` writes it to api/schema.graphql.

Printing the schema needs no database or services, so placeholder settings stand in for any not set.
"""

import os

PLACEHOLDERS = {  # well-formed (the engine parses its URL at import), never connected to
    "DATABASE_URL": "postgresql+asyncpg://unused@localhost/unused",
    "VALKEY_URL": "redis://localhost:6379/0",
    "STORAGE_ENDPOINT_URL": "http://localhost",
    "STORAGE_ACCESS_KEY_ID": "unused",
    "STORAGE_SECRET_ACCESS_KEY": "unused",
    "PHOTO_INCOMING_BUCKET": "unused",
    "PHOTO_PUBLIC_BUCKET": "unused",
    "PHOTO_PUBLIC_BASE_URL": "http://localhost",
}
for name, value in PLACEHOLDERS.items():
    os.environ.setdefault(name, value)
os.environ.setdefault("ENVIRONMENT", "test")

from src.graphql.schema import schema  # noqa: E402 -- after the placeholders above

if __name__ == "__main__":
    print(schema.as_str())

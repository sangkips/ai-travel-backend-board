"""What a failed mutation tells the client."""

from pydantic import ValidationError


def user_message(exc: Exception) -> str:
    """The reason to show the user.

    A Pydantic ValidationError is reduced to its reasons ("Password must be at least 8 characters"): its
    full text names internal models and repeats the submitted values, a password included. Raise the
    GraphQLError ``from None`` too, or the original stays attached and is logged with its values.
    """
    if isinstance(exc, ValidationError):
        return "; ".join(_reason(error) for error in exc.errors(include_input=False, include_url=False))
    return str(exc)


def _reason(error) -> str:
    msg: str = error["msg"]
    # Our own validators' messages are written for users and name what they're about.
    if msg.startswith("Value error, "):
        return msg.removeprefix("Value error, ")
    # Pydantic's built-in ones ("Input should be less than or equal to 5") don't: say which field.
    field = " ".join(str(part) for part in error["loc"]).replace("_", " ").capitalize()
    return f"{field}: {msg}" if field else msg

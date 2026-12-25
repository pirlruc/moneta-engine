"""Which account a withdrawal row belongs to. The description names a card."""

import re

CARD = ("Cetelem", "Plutus")
_PREFIX = re.compile(rf"^({'|'.join(CARD)}) - (.*\S.*)$")


def routed(description: str) -> tuple[str, str]:
    """Split the card name from a description.

    Returns:
        The account name, `Cash` when no card is named, and the description without it.
    """
    found = _PREFIX.match(description)
    if found is None:
        return "Cash", description
    return found.group(1), found.group(2).strip()

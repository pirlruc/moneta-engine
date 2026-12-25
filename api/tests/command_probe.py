"""What a command loads, asked in a new interpreter. This module imports nothing of the engine."""

import sys

_HEAVY = ("fastapi", "moneta.app", "sklearn")


def loaded_after(words: tuple[str, ...]) -> list[str]:
    """Run one command and name the heavy modules that are loaded afterwards.

    Returns:
        The names, empty for a light command.
    """
    from moneta.entry import main

    main(words)
    return [name for name in _HEAVY if name in sys.modules]

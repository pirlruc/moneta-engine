"""The seeded taxonomy must carry both languages."""


def incomplete_labels(rows: list[tuple[str, dict[str, object]]]) -> list[str]:
    """Name the rows whose pt-PT or en label is missing.

    Returns:
        The codes that are not bilingual.
    """
    missing: list[str] = []
    for code, label in rows:
        if _blank(label, "pt-PT") or _blank(label, "en"):
            missing.append(code)
    return missing


def _blank(label: dict[str, object], key: str) -> bool:
    """Return whether a label entry is missing or blank."""
    value = label.get(key)
    return not isinstance(value, str) or not value.strip()

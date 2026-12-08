"""The fitted classifier for this process. It is never written to disk."""

from moneta_classify.model import MemoryModel

_MODELS: dict[str, MemoryModel] = {}


def remember(version: str, model: MemoryModel) -> None:
    """Keep the only live model. A new version replaces the previous one."""
    _MODELS.clear()
    _MODELS[version] = model


def current() -> MemoryModel | None:
    """Return the model this process holds.

    Returns:
        The model, or None when nothing has been fitted here.
    """
    if not _MODELS:
        return None
    return next(iter(_MODELS.values()))


def loaded(version: str) -> bool:
    """Return whether this process already holds that version."""
    return version in _MODELS


def reset_memory() -> None:
    """Drop the in-process model. Tests use this between cases."""
    _MODELS.clear()

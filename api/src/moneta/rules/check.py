"""Validate a match and an action before a rule is stored."""

from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Category, HouseholdMember, Scope, SplitTemplate, Subcategory, Tag
from moneta_classify.rule_compile import compile_tree
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.rule_actions import ClassifyAction, SplitAction, TagAction
from moneta_contracts.rules import parse_match

_Action = ClassifyAction | SplitAction | TagAction


def errors_of(exc: ContractInvalid) -> list[dict[str, object]]:
    """Copy contract errors without the rejected value.

    Returns:
        The pointer, code, and message of each error.
    """
    found: list[dict[str, object]] = []
    for error in exc.errors:
        item: dict[str, object] = {}
        item["pointer"] = error.pointer
        item["code"] = error.code
        item["message"] = error.message
        found.append(item)
    return found


def checked_match(
    payload: dict[str, object],
) -> tuple[dict[str, object] | None, str | None, list[dict[str, object]]]:
    """Validate the tree and compile its patterns.

    Returns:
        The tree, or a refusal code and the pointer errors.
    """
    try:
        tree = parse_match(payload).tree
        compile_tree(tree, "/match")
    except ContractInvalid as exc:
        code = "invalid_regex" if _regex(exc) else "rule_invalid"
        return None, code, errors_of(exc)
    return tree, None, []


def checked_action(db: DbSession, payload: dict[str, object]) -> tuple[_Action | None, str | None]:
    """Validate the action and its codes.

    Returns:
        The action and None, or None and a refusal code.
    """
    action = _parse_action(payload)
    if action is None:
        return None, "rule_invalid"
    if not _known(db, action):
        return None, "rule_reference_invalid"
    return action, None


def action_json(action: _Action) -> dict[str, object]:
    """Copy an action into the JSON stored on the rule.

    Returns:
        The action object.
    """
    if isinstance(action, SplitAction):
        return {"type": "split", "template_id": str(action.template_id)}
    if isinstance(action, TagAction):
        return {"type": "tag", "tags": list(action.tags)}
    return _classify_json(action)


def _regex(exc: ContractInvalid) -> bool:
    """Return whether RE2 rejected a pattern."""
    return any(error.code == "invalid_regex" for error in exc.errors)


def parsed_action(payload: dict[str, object]) -> _Action | None:
    """Read a stored action.

    Returns:
        The action, or None when the type is unknown.
    """
    return _parse_action(payload)


def _parse_action(payload: dict[str, object]) -> _Action | None:
    """Read classify, split, or tag.

    Returns:
        The action, or None.
    """
    kind = payload.get("type")
    if kind == "classify":
        return _model(ClassifyAction, payload)
    if kind == "split":
        return _model(SplitAction, payload)
    if kind == "tag":
        return _model(TagAction, payload)
    return None


def _model(model: type[_Action], payload: dict[str, object]) -> _Action | None:
    """Validate one action model.

    Returns:
        The model, or None.
    """
    try:
        return model.model_validate(payload)
    except ValidationError:
        return None


def _known(db: DbSession, action: _Action) -> bool:
    """Return whether every code the action names is still in use."""
    if isinstance(action, SplitAction):
        return db.get(SplitTemplate, action.template_id) is not None
    if isinstance(action, TagAction):
        return _tags(db, action.tags)
    return _classify(db, action)


def _classify(db: DbSession, action: ClassifyAction) -> bool:
    """Return whether the classify codes resolve."""
    category = _category(db, action.category_code)
    if category is None:
        return False
    if action.scope_code is not None and not _scope(db, action.scope_code):
        return False
    if not _subcategory(db, category.id, action.subcategory_code):
        return False
    if action.beneficiary_id is not None and db.get(HouseholdMember, action.beneficiary_id) is None:
        return False
    return _tags(db, action.tags)


def _classify_json(action: ClassifyAction) -> dict[str, object]:
    """Copy a classify action.

    Returns:
        The action object.
    """
    body: dict[str, object] = {"type": "classify", "category_code": action.category_code}
    if action.scope_code is not None:
        body["scope_code"] = action.scope_code
    if action.subcategory_code is not None:
        body["subcategory_code"] = action.subcategory_code
    if action.beneficiary_id is not None:
        body["beneficiary_id"] = str(action.beneficiary_id)
    body["tags"] = list(action.tags)
    return body


def _category(db: DbSession, code: str) -> Category | None:
    """Return an active category.

    Returns:
        The category, or None.
    """
    stmt = select(Category).where(Category.code == code, Category.active.is_(True))
    return db.scalars(stmt).first()


def _scope(db: DbSession, code: str) -> bool:
    """Return whether the scope exists."""
    return db.scalars(select(Scope.id).where(Scope.code == code)).first() is not None


def _subcategory(db: DbSession, category_id: UUID, code: str | None) -> bool:
    """Return whether a subcategory is absent or active under the category."""
    if code is None:
        return True
    stmt = select(Subcategory.id).where(
        Subcategory.category_id == category_id,
        Subcategory.code == code,
        Subcategory.active.is_(True),
    )
    return db.scalars(stmt).first() is not None


def _tags(db: DbSession, tags: list[str]) -> bool:
    """Return whether every tag name exists."""
    for name in tags:
        if db.scalars(select(Tag.id).where(Tag.name == name)).first() is None:
            return False
    return True

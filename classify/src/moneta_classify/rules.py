"""User-managed classification rules. A rule never confirms a line."""

from moneta_classify.rule_regex import CompiledRegex, compile_regex

__all__ = ["CompiledRegex", "compile_regex"]

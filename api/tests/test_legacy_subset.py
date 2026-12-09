"""Subset search for staged legacy amounts."""

from moneta.migration.groups import group_rows
from moneta.migration.subset import Part, matching_subset


def test_an_empty_sheet_has_no_groups() -> None:
    """A sheet with no bank rows produces no groups."""
    assert not group_rows(())


def test_the_shortest_subset_wins() -> None:
    """A single part beats a pair that sums to the same amount."""
    parts = (
        Part(1, 2),
        Part(2, 3),
        Part(3, 5),
        Part(4, 1),
        Part(5, 4),
    )
    chosen = matching_subset(parts, 5)
    assert chosen == (Part(3, 5),)


def test_equal_subsets_keep_the_earlier_rows() -> None:
    """Two pairs that sum to the target keep the earlier row numbers."""
    parts = (Part(1, 1), Part(2, 4), Part(3, 2), Part(4, 3))
    chosen = matching_subset(parts, 5)
    assert chosen == (Part(1, 1), Part(2, 4))


def test_a_later_mask_can_still_be_the_earlier_rows() -> None:
    """A subset found later replaces one that starts on a higher row number."""
    parts = (Part(1, 1), Part(2, 2), Part(3, 3), Part(4, 4))
    chosen = matching_subset(parts, 5)
    assert chosen == (Part(1, 1), Part(4, 4))


def test_a_ninth_part_is_not_searched() -> None:
    """Only the first eight parts, in row order, are candidates."""
    early = tuple(Part(index, 1) for index in range(1, 9))
    chosen = matching_subset((*early, Part(9, 9)), 9)
    assert chosen is None


def test_no_subset_sums_to_the_target() -> None:
    """An empty list and a list that cannot sum both miss."""
    assert matching_subset((), 1) is None
    assert matching_subset((Part(1, 1), Part(2, 2)), 4) is None

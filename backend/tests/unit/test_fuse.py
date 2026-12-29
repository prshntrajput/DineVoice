from uuid import UUID

from app.modules.search.queries import fuse

A, B, C, D = (UUID(int=number) for number in range(1, 5))


def test_a_point_in_both_lists_wins_over_two_first_places() -> None:
    assert fuse([A, B], [C, B]) == [B, A, C]


def test_one_empty_list_changes_nothing() -> None:
    assert fuse([A, B, C], []) == [A, B, C]
    assert fuse([], []) == []


def test_every_point_comes_back_once() -> None:
    assert fuse([A, B, C, D], [D, C, B, A]) == [A, D, B, C]

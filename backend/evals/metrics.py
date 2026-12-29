"""Compares what the AI found with what it should have found."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol


class PointLike(Protocol):
    """Both our expected points and the AI's observations look like this."""

    @property
    def category(self) -> str: ...
    @property
    def aspect(self) -> str: ...
    @property
    def sentiment(self) -> str: ...


@dataclass(frozen=True)
class Score:
    right: int = 0
    found: int = 0  # everything the AI found
    expected: int = 0  # everything it should have found

    def __add__(self, other: "Score") -> "Score":
        return Score(
            self.right + other.right, self.found + other.found, self.expected + other.expected
        )

    @property
    def precision(self) -> float:
        """How much of what the AI found is right? Low = complaints that nobody made."""
        return self.right / self.found if self.found else 1.0

    @property
    def recall(self) -> float:
        """How much of the right things did the AI find? Low = missed complaints."""
        return self.right / self.expected if self.expected else 1.0

    @property
    def f1(self) -> float:
        """One number for both. It is only high when precision and recall are both high."""
        total = self.precision + self.recall
        return 2 * self.precision * self.recall / total if total else 0.0


@dataclass(frozen=True)
class Comparison:
    matches: list[tuple[PointLike, PointLike]]  # (expected, found)
    missed: list[PointLike]
    extra: list[PointLike]

    @property
    def score(self) -> Score:
        right = len(self.matches)
        return Score(right, found=right + len(self.extra), expected=right + len(self.missed))

    @property
    def same_aspects(self) -> int:
        return sum(same_aspect(expected, found) for expected, found in self.matches)


def same_aspect(first: PointLike, second: PointLike) -> bool:
    return first.aspect.casefold() == second.aspect.casefold()


def compare(expected: Sequence[PointLike], found: Sequence[PointLike]) -> Comparison:
    """A found point is right when category and sentiment match an expected one.

    Each expected point can be used only once, so saying the same thing twice is a mistake.
    """
    matches: list[tuple[PointLike, PointLike]] = []
    missed = list(expected)
    extra = list(found)

    # Points with the same aspect go together first. "waiter" for "staff" is accepted after that.
    for aspect_must_match in (True, False):
        for wanted in list(missed):
            for candidate in extra:
                same_point = (candidate.category, candidate.sentiment) == (
                    wanted.category,
                    wanted.sentiment,
                )
                if same_point and (same_aspect(wanted, candidate) or not aspect_must_match):
                    matches.append((wanted, candidate))
                    missed.remove(wanted)
                    extra.remove(candidate)
                    break
    return Comparison(matches, missed, extra)


def score_by_category(comparisons: Iterable[Comparison]) -> dict[str, Score]:
    scores: dict[str, Score] = {}

    def add(category: str, score: Score) -> None:
        scores[category] = scores.get(category, Score()) + score

    for comparison in comparisons:
        for wanted, _ in comparison.matches:
            add(wanted.category, Score(right=1, found=1, expected=1))
        for point in comparison.missed:
            add(point.category, Score(expected=1))
        for point in comparison.extra:
            add(point.category, Score(found=1))
    return scores


def recall_at(limit: int, expected: Collection[str], found: Sequence[str]) -> float:
    """How many of the right points are in the first places? 1.0 = all of them."""
    return len(set(expected) & set(found[:limit])) / min(limit, len(expected))


def reciprocal_rank(expected: Collection[str], found: Sequence[str]) -> float:
    """How far up is the first right point? 1 for place one, 1/2 for place two, 0 for nowhere."""
    places = (place for place, point in enumerate(found, start=1) if point in expected)
    first = next(places, None)
    return 1 / first if first else 0.0

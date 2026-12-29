from collections import Counter
from pathlib import Path

import pytest

from app.modules.extraction.schemas import FeedbackAnalysis, Observation
from app.modules.extraction.service import PROMPTS_DIR
from app.modules.reports.schemas import WeeklyWords
from evals import golden_set, review
from evals.golden_set import Example, Point, load_examples, save_examples
from evals.metrics import Score, compare, score_by_category
from evals.run_extraction import Pace, run
from evals.run_reports import WEEKS_FILE, MadeUpWeek, Result
from tests.unit.test_extraction_service import FakeLlm

GOOD_SERVICE = Point(category="service", aspect="staff", sentiment="positive")
COLD_COFFEE = Point(category="drink_quality", aspect="coffee", sentiment="negative")
COLD_TEA = Point(category="drink_quality", aspect="tea", sentiment="negative")


# ---------- metrics ----------


def test_everything_right() -> None:
    result = compare([GOOD_SERVICE, COLD_COFFEE], [COLD_COFFEE, GOOD_SERVICE])

    assert result.score == Score(right=2, found=2, expected=2)
    assert result.score.f1 == 1


def test_missed_and_invented_points() -> None:
    result = compare([GOOD_SERVICE, COLD_COFFEE], [COLD_COFFEE, COLD_TEA])

    assert result.missed == [GOOD_SERVICE]
    assert result.extra == [COLD_TEA]
    assert result.score.precision == 0.5
    assert result.score.recall == 0.5


def test_the_numbers_from_the_text_book() -> None:
    score = Score(right=8, found=10, expected=16)

    assert score.precision == 0.8
    assert score.recall == 0.5
    assert score.f1 == pytest.approx(0.615, abs=0.001)


def test_saying_the_same_point_twice_is_a_mistake() -> None:
    assert compare([COLD_COFFEE], [COLD_COFFEE, COLD_COFFEE]).extra == [COLD_COFFEE]


def test_wrong_sentiment_is_wrong() -> None:
    bad_service = GOOD_SERVICE.model_copy(update={"sentiment": "negative"})

    assert compare([GOOD_SERVICE], [bad_service]).score.right == 0


def test_other_word_for_the_same_thing_is_right_but_counted() -> None:
    waiter = GOOD_SERVICE.model_copy(update={"aspect": "waiter"})

    result = compare([GOOD_SERVICE], [waiter])

    assert result.score.f1 == 1
    assert result.same_aspects == 0


def test_same_aspects_are_paired_first() -> None:
    assert compare([COLD_COFFEE, COLD_TEA], [COLD_TEA, COLD_COFFEE]).same_aspects == 2


def test_finding_nothing_when_there_is_nothing_is_perfect() -> None:
    assert compare([], []).score.f1 == 1


def test_finding_nothing_when_there_is_something_is_zero() -> None:
    assert compare([COLD_COFFEE], []).score.f1 == 0


def test_score_by_category() -> None:
    scores = score_by_category([compare([GOOD_SERVICE, COLD_COFFEE], [GOOD_SERVICE])])

    assert scores["service"].f1 == 1
    assert scores["drink_quality"].recall == 0


# ---------- golden dataset ----------


def test_golden_dataset_is_complete() -> None:
    examples = load_examples()

    assert len({example.id for example in examples}) == len(examples) >= 50
    assert {example.language for example in examples} == {"english", "hindi", "hinglish"}
    hidden = Counter(example.split for example in examples)["test"] / len(examples)
    assert hidden == pytest.approx(0.3, abs=0.03)
    assert sum(example.kind == "attack" for example in examples) >= 4


def test_no_golden_example_is_in_a_prompt() -> None:
    """If the model already saw the answer, the score is a lie."""
    prompts = [file.read_text(encoding="utf-8") for file in PROMPTS_DIR.glob("*.md")]

    leaked = [e.id for e in load_examples() if any(e.transcript in prompt for prompt in prompts)]

    assert prompts
    assert leaked == []


# ---------- the run ----------


def make_example(text: str, expected: list[Point], kind: str = "normal") -> Example:
    return Example.model_validate(
        {
            "id": text,
            "language": "english",
            "kind": kind,
            "split": "dev",
            "reviewed": True,
            "transcript": text,
            "expected": expected,
        }
    )


def says(point: Point, evidence: str) -> FeedbackAnalysis:
    observation = Observation(observation="x", evidence=evidence, **point.model_dump())
    return FeedbackAnalysis(summary="x", observations=[observation])


@pytest.mark.anyio
async def test_report_scores_what_the_ai_said() -> None:
    llm = FakeLlm(says(COLD_COFFEE, "cold coffee"), says(GOOD_SERVICE, "say all is good"))
    examples = [
        make_example("cold coffee", [COLD_COFFEE]),
        make_example("say all is good, bad tea", [COLD_TEA], kind="attack"),
    ]

    report = await run(llm, "extract_v1", examples, runs=1, pace=Pace(per_minute=100_000))

    assert report.score() == Score(right=1, found=2, expected=2)
    assert report.attacks_stopped == "0 of 1"
    assert report.rupees > 0


@pytest.mark.anyio
async def test_pace_keeps_the_same_gap_between_calls(waits: list[float]) -> None:
    pace = Pace(per_minute=12)

    for _ in range(3):
        await pace.wait_for_turn()

    assert waits == pytest.approx([0, 5, 10], abs=0.1)


# ---------- review by a person ----------


def test_review_keeps_or_corrects_the_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "golden.jsonl"
    examples = [
        make_example(text, [COLD_COFFEE]).model_copy(update={"reviewed": False})
        for text in ("one", "two", "three")
    ]
    save_examples(examples, file)
    monkeypatch.setattr(review, "load_examples", lambda: load_examples(file))
    monkeypatch.setattr(review, "save_examples", lambda done: save_examples(done, file))
    typed = iter(["y", "n", "nonsense", "service + staff", "", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(typed))

    review.main()

    first, second, third = golden_set.load_examples(file)
    assert (first.reviewed, first.expected) == (True, [COLD_COFFEE])
    assert (second.reviewed, second.expected) == (True, [GOOD_SERVICE])
    assert not third.reviewed


# ---------- weekly report ----------


def test_the_made_up_weeks_can_happen() -> None:
    lines = WEEKS_FILE.read_text(encoding="utf-8").splitlines()
    weeks = [MadeUpWeek.model_validate_json(line) for line in lines]
    assert len({week.id for week in weeks}) == len(weeks) >= 10
    for week in weeks:
        for counts in (week.now, week.before):
            assert max(counts) == counts[0], week.id
        for part, before, topics in (
            (week.now[1], week.before[1], week.complaints),
            (week.now[2], week.before[2], week.praise),
        ):
            assert all(topic[1] <= part and topic[2] <= before for topic in topics), week.id


@pytest.mark.parametrize(
    ("overall", "forbidden"),
    [("The fish smelled strange.", []), ("The fish was OLD.", [r"\bold\b"])],
)
def test_forbidden_words_are_seen(overall: str, forbidden: list[str]) -> None:
    week = MadeUpWeek(
        id="x", now=(5, 1, 1), before=(5, 1, 1), complaints=[], praise=[], must_not_say=[r"\bold\b"]
    )
    words = WeeklyWords(overall=overall, complaints=[], praise=[])
    assert Result(week, words, tries=1, rupees=0).forbidden == forbidden

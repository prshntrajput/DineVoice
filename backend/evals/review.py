"""Shows each golden example, so a person can say if the expected points are right.

uv run python -m evals.review
"""

from typing import get_args

from pydantic import ValidationError

from app.modules.extraction.schemas import Category
from evals.golden_set import Example, Point, load_examples, save_examples

SENTIMENTS = {"+": "positive", "-": "negative", "0": "neutral"}


def show(example: Example) -> None:
    print(f"\n--- {example.id} ---\n{example.transcript}\n")
    for point in example.expected:
        print(f"  {point.category} | {point.aspect} | {point.sentiment}")
    if not example.expected:
        print("  (no feedback in this text)")


def parse_point(line: str) -> Point:
    """Read a line like: drink_quality - cold coffee"""
    category, sign, aspect = line.split(maxsplit=2)
    return Point.model_validate(
        {"category": category, "aspect": aspect, "sentiment": SENTIMENTS[sign]}
    )


def ask_for_points() -> list[Point]:
    print("Write one point on each line: category, then + or - or 0, then the thing.")
    print("Example: drink_quality - cold coffee")
    print(f"Categories: {', '.join(get_args(Category))}")
    print("Press Enter on an empty line when you are done.")
    points: list[Point] = []
    while line := input("> ").strip():
        try:
            points.append(parse_point(line))
        except (ValueError, KeyError, ValidationError):
            print("I did not understand that line. Please write it again.")
    return points


def main() -> None:
    examples = load_examples()
    for example in examples:
        if example.reviewed:
            continue
        show(example)
        answer = ""
        while answer not in ("y", "n", "q"):
            answer = input("Are these points right? y = yes, n = no, q = stop: ").strip().lower()
        if answer == "q":
            break
        if answer == "n":
            example.expected = ask_for_points()
        example.reviewed = True
        save_examples(examples)  # after each answer, so you can stop at any time

    done = sum(example.reviewed for example in examples)
    print(f"\n{done} of {len(examples)} checked.")


if __name__ == "__main__":
    main()

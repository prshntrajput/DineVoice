"""Loads the golden dataset: feedback with the correct answers, checked by a person.

The sentences are made up. No real customer is in this file.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.modules.extraction.schemas import Category, Sentiment

GOLDEN_FILE = Path(__file__).parent / "golden" / "extraction_v1.jsonl"


class Point(BaseModel):
    category: Category
    aspect: str
    sentiment: Sentiment


class Example(BaseModel):
    id: str
    language: Literal["english", "hindi", "hinglish"]
    kind: Literal[
        "normal", "praise", "nothing", "many", "sarcasm", "attack", "suggestion", "repeat", "spoken"
    ]
    # "dev" is for improving the prompt. "test" stays hidden until the end, so that we notice
    # when a prompt is only good on the examples we looked at.
    split: Literal["dev", "test"]
    reviewed: bool  # True = a person said that the expected points are right
    transcript: str
    expected: list[Point]


def load_examples(file: Path = GOLDEN_FILE) -> list[Example]:
    lines = file.read_text(encoding="utf-8").splitlines()
    return [Example.model_validate_json(line) for line in lines]


def save_examples(examples: list[Example], file: Path = GOLDEN_FILE) -> None:
    lines = [example.model_dump_json() for example in examples]
    file.write_text("\n".join(lines) + "\n", encoding="utf-8")

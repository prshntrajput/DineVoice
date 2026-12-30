"""Checks the AI's words before an owner can read them.

SQL has counted. The AI may repeat a number, but every number that it adds itself is caught here.
"""

from app.core.numbers import numbers_in
from app.core.text import has_only_latin_letters
from app.modules.reports.facts import Week
from app.modules.reports.schemas import TopicWithExamples, WeeklyWords
from app.providers.interfaces import LlmAnswer


def find_problems(answer: LlmAnswer[WeeklyWords], week: Week) -> list[str]:
    """Each text is checked only against its own facts. So 6 for the coffee can't become 6 for
    the bill."""
    words = answer.value
    if words is None:
        return [answer.problem or "The answer was empty."]

    problems = problems_of_text("overall", words.overall, numbers_of_week(week))
    for name, sentences, topics in (
        ("complaints", words.complaints, week.complaints),
        ("praise", words.praise, week.praise),
    ):
        if len(sentences) != len(topics):
            problems.append(f"`{name}` has {len(sentences)} sentences for {len(topics)} topics.")
            continue
        for topic, sentence in zip(topics, sentences, strict=True):
            place = f"{name}, {topic.name}"
            problems += problems_of_text(place, sentence, numbers_of_topic(topic, week))
    return problems


def problems_of_text(place: str, text: str, known: set[str]) -> list[str]:
    problems = [
        f'{place}: the number "{number}" is not in the facts for this text. Leave it out.'
        for number in sorted(numbers_in(text) - known)
    ]
    if not text.strip():
        problems.append(f"{place}: the text is empty.")
    if not has_only_latin_letters(text):
        problems.append(f"{place}: write it in English.")
    return problems


def numbers_of_week(week: Week) -> set[str]:
    counted = {
        str(number)
        for counts in (week.now, week.before)
        for number in (counts.feedbacks, counts.with_complaint, counts.with_praise)
    }
    names = [topic.name for topic in week.complaints + week.praise]  # like "7up"
    return counted | numbers_in(" ".join(names))


def numbers_of_topic(topic: TopicWithExamples, week: Week) -> set[str]:
    # A customer can say a number too: "I waited 40 minutes."
    said = [topic.name, *(example.observation for example in topic.examples)]
    counted = {str(topic.now), str(topic.before), str(week.now.feedbacks)}
    return counted | numbers_in(" ".join(said))

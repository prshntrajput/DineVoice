# DineVoice

Restaurant customers speak their feedback on a tablet, in Hindi, English or Hinglish. DineVoice turns it into clear facts, so the owner knows what to fix.

For example, a customer says:

> "Service अच्छी थी but coffee ठंडी थी"

The goal is to save two separate points, each with the customer's own words as proof:

| Category | About | Feeling | Proof |
|---|---|---|---|
| service | staff | positive | Service अच्छी थी |
| drink_quality | coffee | negative | coffee ठंडी थी |

## Status

This project is in progress.

- [x] Backend setup, with local Postgres, Redis and S3 storage
- [x] Speech to text
- [ ] Turning text into observations with an LLM
- [ ] Measuring how correct the AI is
- [ ] Upload API, database and background jobs
- [ ] Recording screen and owner dashboard
- [ ] Assistant that answers the owner's questions from real feedback

## How speech to text works

1. FFmpeg converts any recording to 16 kHz mono.
2. Silent or too long recordings stop here, before any paid API call.
3. Sarvam accepts at most 30 seconds per request, so longer audio is cut into parts, at a quiet moment where possible.
4. Each part goes to Sarvam's `saaras:v4` model, with retries when the service is busy. The restaurant's dish names can be sent too, which helps with spelling.
5. The texts are joined in order, and the temporary audio is deleted.

## Tech

Python 3.13, FastAPI, Pydantic, Sarvam AI, FFmpeg and Docker Compose. Tested with pytest, mypy (strict) and ruff.

## Run it

You need [uv](https://docs.astral.sh/uv/), FFmpeg, Docker and a [Sarvam](https://www.sarvam.ai) API key.

```bash
cp .env.example backend/.env      # then put your Sarvam key in backend/.env
docker compose -f infra/docker-compose.yml up -d

cd backend
uv sync
uv run fastapi dev app/main.py    # http://127.0.0.1:8000/api/v1/health/live
```

Turn a recording into text:

```bash
uv run python -m app.modules.transcription.cli clip.m4a --menu "paneer tikka, cold coffee"
```

Run the checks. The tests use a fake Sarvam server, so they are free:

```bash
uv run ruff check . && uv run mypy app && uv run pytest
```

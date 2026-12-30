# DineVoice

Restaurant customers speak their feedback on a tablet, in Hindi, English or Hinglish. DineVoice turns it into clear facts, so the owner knows what to fix.

For example, a customer says:

> "Service अच्छी थी but coffee ठंडी थी"

The AI finds two separate points, each with the customer's own words as proof:

| Category | About | Feeling | Proof |
|---|---|---|---|
| service | service | positive | Service अच्छी थी |
| drink_quality | coffee | negative | coffee ठंडी थी |

![A customer speaks on the tablet. The owner opens the cold coffee, sees the customer's own words, and asks why people were unhappy.](pictures/demo.gif)

The customers in this film are made up, the AI is real.

## Status

This project is in progress.

- [x] Backend setup, with local Postgres, Redis and S3 storage
- [x] Speech to text
- [x] Turning text into observations with an LLM
- [x] Measuring how correct the AI is
- [x] Database and upload API
- [x] Worker that processes each recording in the background
- [x] Finding and repeating lost jobs
- [x] Review API for feedback the AI could not read
- [x] Login for owners and managers
- [x] Pairing tablets with a one-time code
- [x] Recording screen for the tablet, in Hindi and English
- [x] Dashboard: feedback list, and one feedback with its proof
- [x] Settings: tablets, managers and menu words
- [x] Correcting feedback the AI could not read
- [x] Home page with counts and trends
- [x] Weekly report
- [x] Search by meaning, by words, and with filters
- [x] Assistant that answers the owner's questions from real feedback
- [x] Limits, alerts and a load test
- [ ] Running on a real server

## The recording screen

The customer sees one big button, a thali. They read a short privacy notice, speak for up to 2 minutes, listen again and send.

- The recording is saved on the tablet before it is sent. If the Wi-Fi is down, the customer still gets a "thank you", and the tablet sends it later, one time.
- If a customer walks away without sending, the recording is deleted after a minute. The next customer can never hear it.
- If the tablet is moved to another restaurant, waiting recordings are deleted and not sent there.
- Chrome records WebM and iPhones record MP4. Both work.

## The dashboard

The first page says how it is going: "6 of 20 customers had a complaint. That is 30%. In the 7 days before, it was 50% (5 of 10)."

![The first page of the dashboard: 16 of 22 customers had a complaint, most of them about the coffee](pictures/home.png)

- Postgres counts, never the AI. A test makes random feedback, counts it again by hand, and both must be equal.
- One customer counts once, even if they complain about the coffee three times.
- A share never stands alone, because "50%" can mean 1 of 2. What nobody has read yet is not counted, and the page says so.
- A click on a number opens exactly the feedbacks behind it.
- Red and green are never in one chart, because many people can't tell them apart.

The owner opens one feedback and sees what the customer said next to what the AI understood. Every point is marked in the customer's own words, like with a text marker, and one click plays the recording. So nobody has to trust the AI blindly.

- The API says where each quote starts and ends. The browser never searches for it, so a changed upper-case letter or an emoji can't mark the wrong words.
- Filters are kept in the address. The owner can save a link like "bad feedback about waiting time".
- Days and times are those of the restaurant, wherever the owner is.
- A login that has ended leads to the login page. A logout that did not reach the server says so, and doesn't pretend.

## The weekly report

Every Monday at 6 in the morning, in the restaurant's own time, the owner gets a report of the last week: the numbers, the top 3 complaints, the top 3 compliments, and a short summary.

- Postgres finds the facts, and the AI only finds the words. It also gets the comparison ready-made, by share: 16 complaints from 80 customers are better than 10 from 20.
- Code checks every number in the AI's text, also "six" and "half". Each sentence is checked only against its own topic, so the 6 of the coffee can't become the 6 of the bill. After 3 wrong texts, the owner gets only the numbers.
- The numbers are saved first. If the AI is down, the report is still there, and the summary comes an hour later.
- Fewer than 5 customers get no summary, because one person would change everything.
- A report holds feedback IDs and not what customers said. If a feedback is deleted, its words are gone from old reports too.
- The job runs every hour and does nothing if the report is finished. So a missed Monday repairs itself, and ten jobs at once still make one report.

## The assistant

The owner asks in English, Hindi or Hinglish: "How many complained about the coffee, and why?"

> **4 of 26 customers complained about coffee**
>
> Customers said that the coffee was cold.
> "Coffee फिर से ठंडी मिली"
> "Coffee ठंडी थी"

```mermaid
flowchart LR
    question([question]) --> understand[understand: the AI fills a form]
    understand --> check{does our code accept it?}
    check -->|no: ask again and show the mistake| understand
    check -->|how many| count[count with SQL]
    check -->|why| search[search by meaning]
    check -->|a poem, please| refuse([not our topic])
    count -->|and why?| search
    search -->|found| write[write: the AI makes sentences]
    search -->|nothing found| nobody([nobody said this])
    write --> proof{is every source real?}
    proof -->|no: ask again and show the mistake| write
    proof -->|yes| answer([answer with proof])
```

- **The AI never writes SQL.** It fills a form with a topic, a feeling and a period. Our code checks the form and builds the query. The form has no field for a restaurant, so even a tricked AI can only ask for things that the owner may see anyway.
- **Numbers never go through the AI.** Postgres counts, and the page shows the number directly. A click on it opens exactly these feedbacks.
- **Every sentence needs a source.** The AI gets the found points with short numbers and must say which ones a sentence comes from. Code refuses a source that doesn't exist, and a number that is not in the source. After 3 wrong texts, the owner sees only the customers' own words.
- **It can say "nobody said this".** The search always finds the closest points, so the AI first has to decide if they answer the question at all. If nobody talked about parking, it doesn't count all customers and call them parking.
- **"And last month?" works.** The AI sees the last 3 questions of the same person in the same conversation, and writes the new one as a complete question. It never sees earlier answers.
- **It can't become expensive.** 10 questions in a minute for each person and 200 in a day for each restaurant. One question costs about 0.10 rupees and takes 3 to 5 seconds.
- **If the AI is down,** the page says so, and the dashboard works as always.

I measured it with 63 questions about a made-up café, where I know the right answers. While I worked on the prompts I looked only at 42 of them. A second AI call reads every sentence next to its sources and judges if they really say the same. I tested this judge too, with right and wrong sentences: it was right in 19 of 20 cases, and once too strict.

| The last run | Result |
|---|---|
| Right answers, 42 practice questions | 41 |
| Right answers, 21 hidden questions | 21 |
| Right numbers | 26 of 26 |
| Sentences that say the same as their source | 44 of 44 |

The one miss: "Which area gets the most praise?" was answered with dishes and not with areas. In two earlier runs the same question was right, so the AI is not the same every time. An earlier run also showed a real mistake. For "How many were unhappy, and why?" the AI sometimes said that no feedback answers this, until one sentence in the prompt made it clear. The questions and the café are made up, and I wrote both, so real owners will find harder ones.

## When the AI can't do it

After 3 wrong answers the AI gives up, and a person takes over. The menu shows how many feedbacks wait for help.

- The manager taps the first and the last word of a quote. Nobody can type one, so a proof is always something the customer really said. The API checks it again.
- The summary is made from the manager's own sentences.
- If two managers work on the same feedback, the first one wins and the second one is told.
- Topics are saved in one spelling, so "Coffee" from a person and "coffee" from the AI are counted together.

## How a recording arrives safely

1. The tablet is checked first. Without a valid token, nothing of the file is read.
2. The upload is counted while it arrives and stopped at 5 MB, whatever its headers say.
3. The first bytes must belong to a real audio type. The file name is never trusted.
4. The audio goes to S3 storage, then one row goes to Postgres. If storage is down, the tablet gets a clear "try again".
5. The tablet makes one ID for each recording. If the Wi-Fi drops and it sends again, even 20 times at once, there is still only one feedback.

## The way of one feedback

The worker's steps are a LangGraph graph. It is a workflow and not an agent: code decides the next step, never the LLM.

```mermaid
flowchart TD
    start([feedback]) --> load
    load -->|nothing saved yet| transcribe
    load -->|transcript is saved| extract
    load -->|points are saved| close
    save --> embed[embed: make it findable]
    close --> embed
    transcribe --> extract
    extract --> validate
    validate -->|good| save
    validate -->|wrong: ask again and show the mistake| extract
    validate -->|wrong 3 times| flag[flag for a manager]
```

`load` looks at what is already in the database, so after a crash the next attempt continues where the last one stopped.

## When the AI is not sure, a person decides

After 3 wrong AI answers, a feedback is marked `needs_review`. A manager reads the transcript and sends the right points.

- People follow the same rules as the AI: every quote must be in the transcript.
- The points are saved as `source = human`. The worker then only finishes the job, without a new AI call that could change them.
- If ten managers approve the same feedback at once, one of them wins. The others get a clear "someone else was faster".
- A feedback of another restaurant looks the same as one that does not exist.

## How the worker stays correct

- The customer gets an answer in a moment. Speech to text and the LLM run later, in a worker that takes jobs from Redis.
- A worker claims a feedback with one SQL statement and gets a secret lock token for 10 minutes. If 20 workers get the same job, only one does it.
- Every save checks the token. A slow worker that lost its lock can't write over the new result.
- The transcript is saved as soon as it exists, so a crash after that never pays for speech to text twice.
- If a service is down, the feedback waits 1 minute, then 5, 15 and 60, then 2, 4 and 8 hours, or as long as the service asks. So Sarvam can be down for a whole night and no recording is lost. After 8 attempts it is marked as failed, and the owner can try it again with one click.
- No database connection is held while waiting for an AI service.
- Every minute a sweeper looks in Postgres for stuck feedback and puts it back in the queue. So a killed worker or a lost Redis loses nothing.

I tested this with real processes: a worker killed with `kill -9` in the middle of a job, Redis stopped during an upload, and Redis restarted while a job was running. Every feedback was finished once, and speech to text was paid once.

## How speech to text works

1. FFmpeg converts any recording to 16 kHz mono.
2. Silent or too long recordings stop here, before any paid API call.
3. Sarvam accepts at most 30 seconds per request, so longer audio is cut into parts, at a quiet moment where possible.
4. Each part goes to Sarvam's `saaras:v4` model, with retries when the service is busy. The restaurant's dish names can be sent too, which helps with spelling.
5. The texts are joined in order, and the temporary audio is deleted.

## How text becomes observations

1. The LLM fills a fixed Pydantic shape: category, sentiment, a short English sentence, and the customer's exact words as evidence.
2. Code checks every quote against the transcript, so an invented complaint is caught.
3. If something is wrong, the LLM sees its exact mistake and tries again, at most 3 times. After that, a person has to look at it.
4. The customer's words are sent as data, apart from our rules, and the prompt says never to follow orders inside them.

All Gemini code is in two small files, `llm.py` and `gemini_embedder.py` in `backend/app/providers`, so the AI company is easy to replace.

## How the search works

The owner asks about "drinks that were not hot enough", and the search finds "The coffee was cold", which a customer said as "Coffee ठंडी थी". The assistant answers from these points.

1. Every point becomes a vector, a list of 768 numbers that holds its meaning. Points are short English sentences, also for Hindi feedback, so a question in any of the three languages finds them.
2. A question is searched in two ways: by meaning with pgvector, and by exact words with the full-text search of Postgres.
3. Reciprocal Rank Fusion joins both lists. It looks only at the places, because the two scores can't be compared.
4. Restaurant, days, category and feeling are filters inside both searches. Filtering afterwards could throw away all 20 candidates.
5. Points that are too far away are left out, so the search can also say "nobody talked about this".

A timed job looks for points without a vector every 10 minutes. So old feedback, a failed call and a new model are the same case and need no extra script. If the AI for vectors is down, the feedback is still finished and on the dashboard.

I measured it with 110 made-up points and 57 questions. 17 of the questions stayed hidden until every setting was fixed:

| Search | recall@8, practice | recall@8, hidden |
|---|---|---|
| By meaning | 0.93 | 0.89 |
| By words | 0.26 | 0.29 |
| Both | 0.93 | 0.89 |

What I learned from it:

- Joining both was not better than meaning alone on this small set. The search by words stays because it is free and also finds points that have no vector yet.
- My first version accepted a point with any one word of the question. That moved wrong points up, so now all important words must match.
- For 3 of the 10 questions that nobody talked about, it still finds something. "Pizza" finds other food. So the assistant checks if the points really answer the question.
- There is no special vector index yet. Postgres compares every point of the restaurant, which took 53 ms for 5,000 points and 341 ms for 36,000 on my laptop. An index like HNSW is faster but can miss points.

## How we know if the AI is right

- `backend/evals/golden` holds 62 made-up feedbacks in English, Hindi and Hinglish, each with the points the AI should find. They include sarcasm, long rambling feedback and prompt injection attacks.
- One command prints precision, recall and F1 by language and category, and compares two prompts side by side.
- About a third of the examples stay hidden while a prompt is being improved, and are used only for the final check.
- When a prompt, the model or the code around it changes, GitHub asks the real AI all practice questions. Below the pass mark, with one wrong number, or with one attack that works, the check is red.
- A new prompt is used only if no language loses more than 0.02 in F1 and all attacks still fail. The current one, `extract_v2`, scored F1 0.98 on the 43 practice examples (v1: 0.95) and 0.99 on the 19 hidden ones (v1: also 0.99). The examples are made up, so real recordings may score lower.
- The weekly report has its own ten made-up weeks, each with a trap: more complaints but a smaller share, a fish that "smelled strange", or orders for the AI hidden in a customer's words. The current prompt wrote a correct text for all of them at the first try.
- Every AI call is logged with its tokens, time and cost in rupees. Langfuse tracing is optional, and in production it never gets the customer's words.

## How restaurants stay apart

- Every transaction first says which restaurant it works for. Postgres Row Level Security then hides the rows of all other restaurants, so a forgotten filter shows nothing instead of someone else's data.
- The app logs in as a database user that can't change tables or turn this protection off.
- Two-column foreign keys stop a feedback from pointing to another restaurant's tablet.

## Limits for speed and money

- **Against a surprise bill:** the AI may cost 200 rupees a day for each restaurant. After that, new recordings are still saved, and the AI reads them after midnight. The home page says so. One feedback can never cause more than 12 LLM calls, even with a bug.
- **The owner sees the cost** of today and of this month, for each kind of work.
- **Against too many requests:** 10 uploads a minute for each tablet, 120 requests a minute for each person, and stricter ones for the login and the assistant. The tablet waits and sends again, so a limit never loses a recording.
- **Not too fast for others:** Sarvam and Google allow only so many calls a minute. All workers count together in Redis and wait for their turn.
- **If Redis is down,** recordings are still taken, because losing them is worse. The login and the assistant stop, because nobody would count the guesses and the money.

## Deleting what customers said

- Recordings are deleted after 30 days. The text has no voice in it and stays.
- The owner can delete one feedback. Its recording, text, points and vectors are gone at once. Reports and old answers of the assistant hold only its ID, so its words are gone there too.
- The file is always deleted before the row. If something stops in between, the row still knows the file, and the next try finishes it.

## Knowing what happens

Every event is one line of JSON:

```json
{"time": "2026-12-30T22:31:07.215+00:00", "level": "INFO", "event": "feedback_read", "request_id": "4d17573f...", "restaurant_id": "7214d896...", "feedback_id": "d56f6a42...", "attempt": 1, "status": "done"}
```

- The number of a request travels with the job, so one ID shows the whole way from the tablet to the points.
- The words of a customer are never in the logs. Even an error is logged only with its type and its place in the code, because its text could hold them. Tests check this with all packages at their most talkative level.
- A small program of its own looks at everything each minute. It sends a message to Slack or Discord when recordings wait too long, when the worker stands still, when too many fail, when Sarvam or Google refuse our key, or when a restaurant gets close to its limit. It tells a problem once, reminds every hour, and says when it is solved.
- I stopped the worker on purpose, and the message came after 5 minutes.

What happens when something is down:

| Down | Customers | The owner |
|---|---|---|
| Sarvam or Google | Notice nothing | New feedback comes later. The dashboard works, the assistant says that it can't answer now |
| Redis | Notice nothing | Can't log in. Who is logged in already sees everything |
| The worker | Notice nothing | New feedback comes when it runs again |
| Postgres or the storage | The tablet keeps the recording and sends it later | The dashboard shows an error |

## How much it can take

200 recordings in one minute from 25 tablets, on my laptop. The AI services are fakes that answer as slowly as the real ones, so the test is free.

| | |
|---|---|
| The customer sees "Thank you" | half in 0.03 s, 95% in 0.07 s |
| The feedback is ready for the owner | half in 6 s, 95% in 47 s |
| All 200 are read | 39 s after the last upload |
| Lost | 0 |

- **The narrowest place is Sarvam's limit,** 150 recordings a minute for one account. A bigger server would not help.
- **With a crash:** the test kills the worker in the middle. The new one picks up what was left. Nothing is lost, and no LLM call is paid twice.
- **What the test found:** waiting recordings overtook each other, and one of them needed 142 seconds. Now they stand in a line, and the slowest one needs 49.

## Login

- Passwords are saved as Argon2id hashes. The cookie holds a random token, and the database holds only its hash.
- After 5 wrong tries in a minute, or 20 in an hour, the account has to wait. The counters are in Redis, so all servers share them. If Redis is down, nobody can log in, because then nobody would count the guesses.
- A wrong email and a wrong password give the same answer after the same slow check. So nobody can find out who has an account.
- A new password ends all other logins at once.
- The API refuses changes that come from another website, by checking the `Origin` header on every route.

## Connecting a tablet

1. The owner adds a tablet and gets a code like `5HXM-QNPV`. It works once, for 10 minutes.
2. Someone types the code on the tablet. The tablet gets its own secret cookie and can only send feedback.
3. If the owner was logged in on that tablet, that login ends. Customers will hold it.
4. A lost tablet is removed by the owner, and its next upload is refused. Its old feedback stays.

Only owners can add or remove tablets and managers. The API checks the role, and Postgres checks again: even a mistake in our code can't create another owner, or touch another restaurant's people and tablets.

## Tech

Next.js, React, TypeScript, Tailwind CSS, Recharts, Python 3.13, FastAPI, Pydantic, LangChain, LangGraph, Gemini, Sarvam AI, Langfuse, PostgreSQL with pgvector, S3, SQLAlchemy, Alembic, Redis, Taskiq, FFmpeg, Docker Compose, Caddy and GitHub Actions. Tested with pytest, Playwright, mypy (strict) and ruff.

## Running it on a server

One server with 2 GB of memory is enough. Only Caddy can be reached from outside, and it takes care of HTTPS. The images are built by GitHub Actions, and only after all checks passed.

Try the same setup on your own computer first. It takes the two API keys from `backend/.env` and brings its own storage:

```bash
infra/trial.sh up       # then open https://localhost:8443
infra/smoke.sh          # checks the door, the rights, and a backup with its way back
infra/trial.sh down     # stops it and deletes its data
```

On the server you need Docker, this repository, a domain that points to the server, and two private S3 buckets: one for audio, one for backups. The key for them needs no other rights. Give the audio bucket a rule that deletes everything after 31 days, as a second safety net.

```bash
cp infra/.env.example infra/.env      # then fill it in
infra/deploy.sh VERSION               # the number of a commit with green checks

# the first owner
export TAG=VERSION
docker compose --env-file infra/.env -f infra/docker-compose.prod.yml \
  run --rm migrate python -m app.modules.auth.cli "Test Cafe" owner@example.com
```

- **A new version:** `infra/deploy.sh` first copies the database, then changes the tables while the old version still runs, and then starts the new one. If it does not start, the old one comes back by itself. I tried it with a broken version: nobody who opened the site in that time saw an error, the slowest answer took 13 seconds.
- **Going back:** the same command with the older number. A new version may only add to the tables, so the older one still understands them.
- **Backup:** one copy each day goes to the second bucket and is kept for 14 days. The monitor sends a message if there is no new one. `infra/restore.sh` puts a copy into a new database next to the real one, and every push to GitHub tries that once.
- **The programs have few rights:** they are not root, can't change their own files, and Postgres and Redis have no way to the internet. The API doesn't know the password of the owner of the tables.
- **The browser runs only our own scripts.** Each page has a new secret number, and a script without it is blocked.
- **From outside,** let a free uptime service ask `/api/v1/health/ready`. The monitor lives on the same server, so it can't tell you that the whole server is down.

## Run it

You need [uv](https://docs.astral.sh/uv/), Node.js 20 or newer, FFmpeg, Docker, a [Sarvam](https://www.sarvam.ai) API key and a [Gemini](https://aistudio.google.com) API key.

```bash
cp .env.example backend/.env      # then put your two API keys in backend/.env
docker compose -f infra/docker-compose.yml up -d --wait

cd backend
uv sync
uv run alembic upgrade head      # makes the tables
uv run fastapi dev app/main.py    # http://127.0.0.1:8000/api/v1/health/live

# in a second terminal, the worker
uv run taskiq worker app.worker:broker --workers 1 --max-async-tasks 20

# in a third terminal, the timed jobs
uv run taskiq scheduler app.scheduler:scheduler

# if you like, the program that watches everything
uv run python -m app.monitor

# in a fourth terminal, the web app
cd web
npm install
npm run dev                       # http://localhost:3000
```

Make the first owner, then log in at http://localhost:3000:

```bash
uv run python -m app.modules.auth.cli "Test Cafe" owner@example.com    # prints a password
```

Then connect a tablet. A private window of your browser works too:

1. Open **Settings**, add a tablet and copy its code.
2. In the private window, open http://localhost:3000/pair, type the code and speak. A normal window would log you out, because a tablet for customers must not stay logged in as the owner.
3. The feedback appears in the dashboard after some seconds.

You can also send a recording without the web app:

```bash
uv run python -m app.modules.devices.cli "Test Cafe" --menu "paneer tikka, cold coffee"

curl http://127.0.0.1:8000/api/v1/feedback -b "dinevoice_device=PUT_THE_TOKEN_HERE" \
  -F audio=@clip.m4a -F client_submission_id=$(uuidgen) -F consent_version=v1
```

Turn a recording into text:

```bash
uv run python -m app.modules.transcription.cli clip.m4a --menu "paneer tikka, cold coffee"
```

Turn a recording, or one typed sentence, into observations:

```bash
uv run python -m app.modules.extraction.cli clip.m4a
uv run python -m app.modules.extraction.cli --text "Dal अच्छी थी but service slow थी"
```

Search in the feedback of a restaurant:

```bash
uv run python -m app.modules.search.cli "Test Cafe" "drinks that were not hot enough"
uv run python -m app.modules.search.cli "Test Cafe" "coffee" --sentiment negative --days 30
```

Score the current prompt, or compare two:

```bash
uv run python -m evals.run_extraction
uv run python -m evals.run_extraction --prompt extract_v1 extract_v2 --runs 3
uv run python -m evals.run_reports           # the texts of the weekly report
uv run python -m evals.run_search            # recall@8 of the search
uv run python -m evals.run_assistant         # the answers of the assistant
```

Run the checks. The tests use fake Sarvam and Gemini servers, so they are free. The database and upload tests need Docker running, and use their own database and bucket:

```bash
uv run ruff check . && uv run mypy app evals tests loadtest && uv run pytest
```

Send 200 recordings in one minute and let the worker crash in the middle. Sarvam and Google are fake here, everything else is real:

```bash
uv run python -m loadtest.run
```

Check the web app. The tests open a real browser with a made-up API and a made-up microphone:

```bash
npm run lint && npm run typecheck
npx playwright install chromium   # only the first time
npm test
```

After a change in the API, `npm run types` makes the TypeScript types again.

# MeetBrief

MeetBrief turns a meeting recording into a usable brief: a full transcript, a concise summary, the decisions that were actually made, and the action items that follow from them.

It is built for teams that need a reliable record of what was said, not a generic AI recap.

## Features

- Upload common meeting audio formats (MP3, WAV, M4A, MP4, WEBM, OGG)
- Drag-and-drop upload with file type and size validation
- Real speech-to-text through the OpenAI transcription API
- Segment timestamps when the transcription model provides them
- Structured LLM analysis for summary, decisions, action items, and open questions
- Grounded prompting that refuses invented owners, deadlines, and decisions
- Persistent meeting history in SQLite
- Transcript search, copy actions, Markdown export, and delete with confirmation
- Honest processing stages driven by backend status, not fake percentages

## Architecture

Frontend (HTML, CSS, vanilla JavaScript)
→ Flask backend
→ OpenAI speech-to-text
→ OpenAI LLM analysis
→ SQLite persistence

The browser never sees the API key. Audio is stored locally, transcribed on the server, analyzed on the server, and saved as structured meeting records.

## Tech Stack

- Python 3
- Flask
- SQLite via the standard library `sqlite3` module
- OpenAI Python SDK
- python-dotenv
- HTML, CSS, and vanilla JavaScript

## How It Works

1. A user uploads a recording from the workspace.
2. Flask validates the file, stores it under `uploads/`, and creates a meeting row with status `processing`.
3. A background worker updates the meeting stage to `transcribing` and sends the audio to OpenAI speech-to-text.
4. The transcript and any segment timestamps are stored.
5. The worker updates the stage to `analyzing` and sends the transcript through a structured meeting-analysis prompt.
6. The validated JSON brief is stored and the meeting is marked `completed`.
7. The workspace shows the brief and keeps it in history.

## AI / LLM Approach

### Transcription

MeetBrief uses the OpenAI audio transcriptions API. The default model is `whisper-1` with `verbose_json` so segment timestamps can be stored and displayed. This can be changed with `OPENAI_TRANSCRIPTION_MODEL`.

Speaker identification is not claimed. The product only shows speakers if a future transcription response actually includes them.

### Summarization and extraction

The transcript is the only source of truth. The model is asked to separate:

- Decisions that were agreed
- Action items that someone is expected to do
- Discussion points with no commitment
- Open questions that remain unresolved

### Hallucination prevention

The prompt forbids invented people, dates, and commitments. Unknown owners become `Unassigned`. Unknown deadlines become `Not specified`. The backend validates the JSON before it is stored. Malformed model output is treated as a failure, not displayed as if it were fact.

### Prompt design

Prompt construction lives in `prompts/meeting_analysis.py`, not in the HTTP routes. The request asks for strict JSON matching a schema. If structured output is unavailable for the selected model, the backend retries with JSON-object mode and still validates the result.

## Setup

Use Python 3.10 or later.

```bash
cd MeetBrief
python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

macOS / Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and add your OpenAI API key.

## Environment Variables

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Required for transcription and analysis |
| `OPENAI_TRANSCRIPTION_MODEL` | Defaults to `whisper-1` |
| `OPENAI_SUMMARY_MODEL` | Defaults to `gpt-4o-mini` |
| `MAX_UPLOAD_MB` | Maximum upload size, default `25` |
| `FLASK_SECRET_KEY` | Flask secret for the local app session |
| `OPENAI_SSL_VERIFY` | Defaults to `true`. Set to `false` only if a local proxy blocks verified TLS |

Never commit `.env`. `.env.example` contains names only.

The OpenAI transcription API currently accepts files up to 25 MB. Keep `MAX_UPLOAD_MB` at or below that limit unless you know your account supports larger files.

## Running the Application

```bash
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

The SQLite database is created automatically at `instance/meetbrief.db` on first run.

## Project Structure

```text
MeetBrief/
├── app.py                      # HTTP routes and app startup
├── config.py                   # Environment and upload limits
├── database.py                 # SQLite access
├── prompts/meeting_analysis.py # Analysis prompt and JSON schema
├── services/transcription.py   # OpenAI ASR
├── services/summarization.py   # OpenAI LLM analysis
├── services/processor.py       # End-to-end meeting pipeline
├── templates/index.html        # Application shell
├── static/css/style.css
├── static/js/app.js
├── uploads/                    # Stored recordings
├── instance/                   # SQLite database
├── tests/
├── requirements.txt
├── .env.example
└── README.md
```

## API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Application UI |
| `GET` | `/api/health` | Process health and whether an API key is configured |
| `GET` | `/api/meetings` | Meeting history |
| `POST` | `/api/meetings` | Upload audio and start processing |
| `GET` | `/api/meetings/<id>` | Meeting detail and current stage |
| `DELETE` | `/api/meetings/<id>` | Delete a meeting and its stored audio |
| `GET` | `/api/meetings/<id>/export` | Download a Markdown brief |

`POST /api/meetings` expects `multipart/form-data` with a field named `audio`.

## Error Handling

User-facing errors are returned as JSON:

```json
{ "error": { "message": "...", "code": "..." } }
```

This covers missing files, empty files, unsupported types, oversized uploads, missing or invalid API keys, transcription failures, analysis failures, missing meetings, and unexpected server errors. Stack traces and API keys are not sent to the browser.

## Limitations

- Live microphone capture is not included; upload a recording.
- Speaker diarization is not implemented.
- Very long meetings are limited by the transcription file-size cap.
- Summary quality depends on transcript quality. A noisy or silent recording cannot produce a reliable brief.
- The app is intended for local or single-user evaluation, not multi-tenant production hosting.

## Future Improvements

- Speaker diarization when the transcription API provides it
- Multilingual briefs
- Calendar or Slack follow-up export
- Shared team workspaces
- Full-text search across past meetings

## Tests

```bash
python -m unittest discover -s tests -v
```

These tests cover startup, validation, persistence, analysis JSON handling, and API error paths. They mock OpenAI so they can run without a live API key. Live transcription still requires `OPENAI_API_KEY`.

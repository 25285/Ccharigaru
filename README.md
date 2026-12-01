# DockerBuddy

DockerBuddy is a private, beginner-friendly Q&A app for your Docker notes. It accepts PDF, DOCX, and TXT files, extracts text, splits it into overlapping passages, indexes those passages locally in SQLite, and retrieves relevant notes for each question. Answers are grounded in retrieved note text, and every answer with evidence names its note source.

## Run locally

Requires Python 3.10 or newer.

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Open <http://127.0.0.1:5000>. Without an API key, DockerBuddy uses a local extractive answer mode: it selects relevant sentences from retrieved notes and cites their titles. This mode needs no account or network connection for answering. The interface does load its fonts from Google Fonts; it falls back to system fonts when offline.

## Optional generated answers

Edit `.env` and set `OPENAI_API_KEY`. The default is the OpenAI-compatible `gpt-4o-mini` model. To use another compatible service, set `OPENAI_BASE_URL` to its `/v1` base and `OPENAI_MODEL` to the model name. Restart DockerBuddy after changing environment settings. API credentials remain server-side and are never sent to the browser. If the API is unavailable or the request fails, the app falls back to local extractive answers.

## Hosted deployment

The Dockerfile runs the app with Gunicorn on port 8080. For any public deployment, set `APP_ENV=production` and `DOCKERBUDDY_ACCESS_PASSWORD` in the host's secret/environment settings. Production startup fails closed when the access password is missing; the browser will prompt for HTTP Basic sign-in. Mount persistent storage at `/var/lib/dockerbuddy` so uploaded notes and the SQLite index survive restarts. Set `OPENAI_API_KEY` only if generated answers are wanted. Never commit `.env` or upload note files to the repository.

For Railway, connect this GitHub repository and deploy its root using the included `railway.json`. Add a Railway Volume mounted at `/var/lib/dockerbuddy`, and set `APP_ENV=production` and `DOCKERBUDDY_ACCESS_PASSWORD` in the service variables before making its domain public. The `/healthz` endpoint is the configured health check. `OPENAI_API_KEY` is optional.

For Render, connect this GitHub repository as a Blueprint. `render.yaml` defines a free Docker web service with a `/healthz` check. Set `DOCKERBUDDY_ACCESS_PASSWORD` as a secret when prompted. The free service has no persistent disk: uploaded notes and the SQLite index are erased whenever Render restarts, redeploys, or spins the service down. Free web services spin down after 15 minutes without traffic and can take about a minute to wake up. Use paid hosting with persistent storage if you need notes to survive restarts.

The LLM prompt receives only the question and retrieved note passages. The server independently creates source titles from the retrieved notes, so the model cannot invent citations. Requests classified as unrelated to Docker are declined before retrieval or API use. If notes do not provide enough lexical evidence, the app returns the requested missing-context response and suggests Docker images or containers.

## Notes and privacy

- Uploaded files, extracted passage indexes, and the SQLite database are saved under `data/` beside the app. Keep this folder private; delete a note in the sidebar to remove its file and indexed passages.
- Supported uploads: PDF, DOCX, and UTF-8 text files, up to 20 MB by default (`MAX_UPLOAD_MB` changes the limit).
- PDF text extraction does not perform OCR. Scanned image-only PDFs need OCR first.
- Retrieval uses a small BM25-style lexical ranker with sentence overlap. It is transparent and dependency-light, but semantic matches that use entirely different words may be missed.
- For a private, single-user local deployment, the development server is bound to `127.0.0.1`. Do not expose it to a network without adding authentication and production hosting controls.

## Project files

- `app.py` — Flask API, extraction, chunking, retrieval, and grounded answering
- `templates/index.html` and `static/` — responsive chat and notes interface
- `.env.example` — optional LLM and upload settings
- `data/` — created automatically when the app starts

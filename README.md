# DockerBuddy

A guest workspace for asking Docker questions about PDF, DOCX and TXT notes. Click a suggested question to load sample notes and try a complete example.

## Run

Use Python 3.12 and install with `pip install -r requirements.txt`. Run `python app.py` and open http://127.0.0.1:5000. Run `python test_guests.py` to check isolation, quotas and cleanup.

## Hosting

Deploy the Dockerfile on Render with APP_ENV=production over HTTPS. Use one Gunicorn worker as configured. A process restart rotates session signing keys. No password is required. The former shared database is never loaded. Remove legacy data separately if migrating persistent storage.

Each browser profile shares one guest session across tabs. Clear the session before sharing a device. Only extracted text and metadata are indexed in SQLite. Session access expires after 30 minutes without a request and the janitor purges expired rows every minute while running and on startup. Free hosting can reset data sooner or pause cleanup while asleep.

Limits per session: five files, 5 MiB each, 250,000 characters each, 100 pages per PDF, 30 POSTs per minute. DOCX archives are limited to 20 MB expanded. No account or API key is needed. Leave OPENAI_API_KEY unset for local extraction. Setting it sends matching passages to the configured provider.

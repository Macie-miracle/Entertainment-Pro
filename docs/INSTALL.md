# Installing and deploying

## With Docker

1. `cp .env.example .env` and fill in `POSTGRES_PASSWORD` and `VE_SECRET_KEY`. `openssl rand -hex 32` makes a good value for each.
2. `docker compose up --build --detach`
3. Open <http://localhost:3000> and create your account.
4. Make yourself administrator: `docker compose exec api python -m app.cli make-admin you@example.com`

The `setup` service prepares the database and downloads missing models each time the stack starts. Update with `git pull && docker compose up --build --detach`.

## Without Docker, for development

You need Python 3.12 or newer, Node.js 22 and FFmpeg.

```sh
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m app.cli download-models      # about 1.1 GB. Name some to get only those: download-models kokoro whisper silero
alembic upgrade head
uvicorn app.main:app --reload          # terminal 1
python -m app.worker                   # terminal 2
```

```sh
cd frontend
npm install
npm run dev                            # terminal 3, then open http://localhost:3000
```

This uses SQLite and keeps everything in `backend/data`.

## Tests

| Command | What it covers | Time |
|---|---|---|
| `pytest -m "not models"` in `backend` | API, jobs, limits, permissions, file safety, provider requests | 50 s |
| `pytest -m models` in `backend` | Speaks 8 languages with the real models and transcribes them back, and clones a voice | 2 min |
| `npm run test:unit` in `frontend` | Khmer number reading, sentence cutting, finding speech, subtitles | 1 s |
| `npm run test:e2e` in `frontend` | The Khmer tools with the real models from Hugging Face (400 MB), also offline. A whole session in a browser with the real models, accessibility in both themes, phone width | 5 min |

Set `VE_TEST_DATABASE_URL` to run the backend tests on an **empty** PostgreSQL database. They delete everything in it.

## Settings

Set these in `backend/.env` or the environment. With Docker, add new ones under `environment` in `docker-compose.yml`.

| Name | Default | Meaning |
|---|---|---|
| `VE_DATABASE_URL` | SQLite in the data folder | `postgresql+psycopg://user:password@host/name` |
| `VE_SECRET_KEY` | made on first run | Encrypts saved provider keys. At least 32 characters. |
| `VE_DATA_DIR` | `backend/data` | Media, models and work files |
| `VE_MODELS_DIR` | `models` in the data folder | Speech models |
| `VE_COOKIE_SECURE` | `false` | Set to `true` behind HTTPS |
| `VE_ALLOW_SIGNUP` | `true` | Whether new people can create accounts |
| `VE_MAX_UPLOAD_MB` | `1000` | Largest upload. The web app itself stops at 1 GB. |
| `VE_MAX_AUDIO_MINUTES` | `180` | Longest upload |
| `VE_STORAGE_QUOTA_MB` | `0` | Storage for each person. `0` means no limit: only the disk counts, and 500 MB of it stays free. Set one when strangers can sign up. |
| `VE_MAX_TTS_CHARACTERS` | `50000` | Longest script |
| `VE_MAX_ACTIVE_JOBS` | `20` | Waiting and running jobs for each person |
| `VE_DEFAULT_CLOUD_BUDGET_USD` | `5` | Monthly cloud limit for new accounts |
| `VE_FREE_…` | none | Optional [free cloud speech for Khmer](ADMIN_GUIDE.md#free-cloud-speech-for-khmer) |
| `VE_MODEL_THREADS` | up to 4 | Processor threads for each model |

`BACKEND_URL` tells the web app where the API is. It is read when the web app is **built**.

## Going live

1. Put a reverse proxy with HTTPS (Caddy, nginx or a cloud load balancer) in front of port 3000. Allow request bodies of 1 GB and responses that take up to 10 minutes.
2. Set `VE_COOKIE_SECURE=true`.
3. Decide on `VE_ALLOW_SIGNUP`. There is no email verification yet, so leave it off unless everyone who can reach the address may have an account.
4. Set up the backups below.
5. Read [what security does not cover yet](SECURITY.md#not-covered-yet).

Only port 3000 needs to be reachable. **More speed:** start more workers with `docker compose up --detach --scale worker=3`; each needs about 1.5 GB of memory. The API and all workers must share the same data folder.

## Backups

Back up three things: the database, the `media` folder, and `VE_SECRET_KEY`. Keep the key apart from the other two.

```sh
docker compose exec -T db pg_dump -U vocal vocal | gzip > vocal-$(date +%F).sql.gz
docker compose cp api:/data/media ./media-backup
```

To restore, start only the database, load the dump, copy the media folder back, then start the rest.

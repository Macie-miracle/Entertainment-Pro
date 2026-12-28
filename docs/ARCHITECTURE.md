# Architecture

```
Browser ──> web (Next.js, port 3000) ──/api──> api (FastAPI) ──> PostgreSQL or SQLite
                                                  │                    ▲
                                              data folder              │ takes jobs
                                          (media, models) <── worker (Python) ──> Azure, ElevenLabs
                                                               │
                                                       local speech models, FFmpeg
```

| Folder | What is in it |
|---|---|
| `backend/app/api` | HTTP endpoints. Each checks who is asking and that they own what they ask for. |
| `backend/app/engines` | One file for each speech provider, the model catalog, and the router that picks between them |
| `backend/app/services` | Script parsing, clean-up, exports, and what each kind of job does |
| `backend/app/jobs.py`, `worker.py` | The queue and the process that empties it |
| `frontend/src/app/(app)` | One folder for each page |
| `frontend/src/components` | The shared parts: player, media picker, job list, voice browser |

## Decisions

**The queue is a database table.** The master prompt suggests Redis. Jobs here last seconds to minutes, so a table is fast enough, survives restarts, and leaves one less system to run and back up. Workers claim rows with `FOR UPDATE SKIP LOCKED`. A worker that stops refreshing its job loses it, and its late results are ignored.

**Models run through ONNX instead of PyTorch.** The image stays small and ordinary processors are enough. The library, sherpa-onnx, must stay on 1.x: version 2 dropped the phonemizer that the Piper voices and most Kokoro languages need.

**Everything speaks through one interface.** Engines take text and return 24 kHz samples, or take a file and return timed text. Speed, pitch, pauses, formats and long scripts are handled once, outside them, so they behave the same everywhere.

**The browser only talks to the web app,** which passes `/api` on. Cookies stay first-party and no cross-origin access is opened.

**No OpenAI voices.** OpenAI shuts down its text-to-speech models on January 6, 2027.

**Khmer is spelled out before it reaches a voice** (`services/khmer.py`). Engines guess differently at "25/12/2026", so the guess is taken away. `tests/test_khmer.py` is the fixed reading test.

**Khmer runs in the browser** (`frontend/src/lib/khmer`), not in the queue, so it is free, private and works offline. A worker downloads the two pinned models from Hugging Face, checks them, keeps them in the browser's cache and runs them with ONNX Runtime Web. The runtime itself is copied into `public/ort` when the web app is built. `public/sw.js` keeps the page's own code, so the page opens without a connection. Subtitle times come from finding speech in the sound (`audio.ts`), not from the model. The page sets `Cross-Origin-Opener-Policy` and `Cross-Origin-Embedder-Policy`, which let the models use several processor cores; anything loaded from another site must therefore allow it.

**The free cloud is a separate route** (`services/free_cloud.py`, `api/khmer.py`). It has its own keys, never uses the ones people save in the Model center, sends each request once, and answers 503 whenever a service might cost money or can't be used. The browser then does the same work itself.

**Number reading exists twice:** `services/khmer.py` and `lib/khmer/text.ts`, because the browser has to do it offline. Both are checked against `backend/tests/khmer_readings.json`. Change them together.

**Free by default.** The app has no plans, credits or locked features. Storage is limited only by the disk unless `VE_STORAGE_QUOTA_MB` is set. The monthly cloud limit is not a lock: it protects people from their own provider's bill.

**The video's picture is prepared when the job is made** (`services/video.py`): it is checked, fitted and stored as one PNG in the person's media folder, and deleted when the job ends. FFmpeg then repeats that one still, which is what makes long videos quick.

## Cloned voices

A `custom_voices` row starts as a draft with a statement and three random code words. The `clone` job (`run_clone`) first finds the statement and its words anywhere in the recording, and takes the voice of whoever reads it. In every recording it then keeps only the pieces with that voice, after removing noise if that finds more of them, and stops when a file has none or there are less than 10 seconds in all. Only then does it make the voice. `is_usable` reads the row again before every piece of speech, which is why withdrawing also stops running jobs. `withdraw` turns the voice off first and then deletes the recordings and the provider's copy; if the provider cannot be reached, `external_id` stays set so it can be tried again. Cloned voices are never picked automatically.

## The router

`rank_voices` and `rank_transcribers` in `engines/__init__.py` sort providers by the user's preference: tested before experimental, verified license before unverified, free before paid. If the first choice fails before saying anything, the next takes over, but only if it costs no more than the price the user approved. A voice someone picked by hand is never swapped.

## Adding a provider

1. Write `engines/yourprovider.py` with `voices`, `synthesize` and `transcribe`. Follow `azure.py`, and send requests through `http.py`, which turns failures into readable messages.
2. Add it to `CLOUD` and `_ORDER` in `engines/__init__.py`, to `CHUNK_CHARS` in `services/runners.py`, and to `Provider` in `api/platform.py`.
3. Add its name to `lib/format.ts` and its description to the Model center page.
4. Add tests like those in `tests/test_engines.py`, and a row to the [register](MODEL_REGISTRY.md).

## Database

Defined in `backend/app/models.py`. After a change, run `alembic revision --autogenerate -m "what changed"` and check the result.

| Table | Holds | If the user is deleted |
|---|---|---|
| `users` | Email, password hash, role, monthly cloud limit | |
| `sessions` | Hashes of sign-in tokens | deleted |
| `api_keys` | Hashes of API keys | deleted |
| `provider_credentials` | Encrypted Azure and ElevenLabs keys | deleted |
| `projects` | Name and description | deleted |
| `media_assets` | Details of each file; the file itself is on disk | deleted, with the files |
| `jobs` | Queue, progress, settings, result or error | deleted |
| `transcripts` | Timed segments as JSON | deleted |
| `pronunciation_rules`, `favorite_voices` | Personal voice settings | deleted |
| `custom_voices` | Cloned and designed voices, the consent and its checks | deleted, with the recordings and the provider's copy |
| `listening_tests`, `listening_ratings` | Khmer listening tests and what each person answered | deleted, with the audio |
| `usage_events` | Characters, seconds and estimated cost for each finished piece | deleted |
| `audit_logs` | Security events | kept, with only an account number |

Deleting a project keeps its files and transcripts.

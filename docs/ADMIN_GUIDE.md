# Administrator guide

**Become an administrator.** Sign up, then run `python -m app.cli make-admin you@example.com` on the server. After that you can promote others under **Administration**.

**What you see there.** Accounts, jobs waiting and running, how many jobs succeed, average time, storage, usage and estimated cost, and the security log (sign-ins, failed sign-ins, keys, account changes).

**People.** *Deactivate* blocks someone at once, including their API keys, and keeps their files. To erase someone, have them use Settings, Delete account.

**You cannot see** other people's scripts, audio or provider keys in the app. Anyone with access to the server's disk can read the audio and scripts.

## Models

`python -m app.cli download-models` fetches whatever is missing and checks each file's fingerprint. Add names to fetch only some, for example `download-models kokoro whisper silero`. To remove a model, delete its folder from the models folder and restart the API and workers. Its languages disappear from the app.

Two models have licenses we could not verify. The app says so next to their voices; see [the register](MODEL_REGISTRY.md) before using them commercially.

## Khmer listening test

Connect Azure AI Speech or ElevenLabs, open **Khmer listening test**, choose a voice and make the test. It speaks about 2,000 characters on your own key, which is about $0.03 with Azure or $0.16 with ElevenLabs. Ask native speakers to sign up and rate it. Only people who say Khmer is their native language count. Copy the results into [the register](MODEL_REGISTRY.md).

Have a native speaker read `backend/app/services/khmer_test_set.py` first. Changing a sentence later makes older results impossible to compare.

## Cloned voices

The security log shows every voice that is withdrawn or deleted, and whether the speaker did it. If someone reports a copy of their voice, deactivate the account that made it.

## When something is wrong

| You see | Do this |
|---|---|
| Jobs stay on "Waiting for a worker" | The worker is not running. `docker compose ps`, then `docker compose logs worker`. |
| "Something went wrong on the server" | The cause is in the worker's log, next to the job's number. |
| "Voice cloning is not installed" | Run `download-models`. It needs the packs `pocket`, `wespeaker` and `silero`, and `whisper` to check statements (`whisper-base-khmer` for Khmer ones). |
| "ElevenLabs could not delete its copy" | The voice is already off here. Try again, or delete it in your ElevenLabs account. |
| No voices at all | The models are missing. Run `download-models`. |
| "The saved key can no longer be read" | `VE_SECRET_KEY` changed. Put the old one back, or enter the provider key again. |
| "Too many attempts" for everyone | Sign-ins are limited by address, and behind a proxy everyone may share one. Wait five minutes. |

A job whose worker stops is picked up by another within two minutes, and given up after three tries. Text already spoken by a paid provider is not bought again.

## Free cloud speech for Khmer

The Languages page works without any of this: Khmer runs on each person's own device. If you like, you can also offer free cloud services. Put the keys in `backend/.env` (or `.env` with Docker) and restart. They stay on the server, are never sent to a browser, and `.env` is not part of the repository.

| Service | Set | How the app knows it is free |
|---|---|---|
| Azure Speech | `VE_FREE_AZURE_KEY`, `VE_FREE_AZURE_REGION` (such as `southeastasia`), `VE_FREE_AZURE_TIER=F0` | You confirm it. Look at **Pricing tier** on the resource in the Azure portal. |
| Google Gemini | `VE_FREE_GEMINI_KEY`, `VE_FREE_GEMINI_BILLING=none` | You confirm it. The key's project must show **Free tier** in Google AI Studio. |
| ElevenLabs | `VE_FREE_ELEVENLABS_KEY` | The app asks ElevenLabs before use: free plan, no overage, and free credits left. |

**The two confirmations matter.** Azure and Google don't tell the app which plan a key belongs to. If you confirm F0 for a paid resource, or later add billing to the Google project, those requests will be billed. Leave the confirmation empty when you are not sure, and the service stays off.

When a service refuses, runs out or can't be reached, the same text or recording is processed on the person's device. Requests are never repeated, and a used-up quota is left alone for ten minutes. These keys are separate from the ones people add in the Model center, which can cost money and are never used by the Languages page.

The free tier of Gemini lets Google use what is sent to improve its products. The page says so before anyone uses it. Google asks for a paid plan when serving people in the EEA, Switzerland or the United Kingdom.

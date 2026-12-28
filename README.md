# Vocal Expert AI

Turn scripts into speech, recordings into text, and rough audio into clean audio, in one web app with an API.

Speech runs on your own server with open models, for free. Khmer runs free on each person's own device, also without internet. Connect an Azure AI Speech or ElevenLabs key to add more voices.

**Status:** Phase 01 (Foundation) and the Core Audio MVP of the master prompt, plus audio clean-up and most of Khmer and advanced voice. Everything in the app works; nothing is a mock-up, but the Azure and ElevenLabs parts have not been tried with a live account. What is not built yet is listed in the [roadmap](docs/ROADMAP.md).

## Start it

You need Docker and about 4 GB of free disk space and memory.

```sh
cp .env.example .env    # then fill in the two values
docker compose up --build
```

The first start downloads about 1.4 GB of speech models. Then open <http://localhost:3000> and create an account. To run it without Docker, see [Installing](docs/INSTALL.md).

## What it does

- **Text to speech:** 11 languages out of the box (4 of them experimental), one voice or a whole cast, with speed, pitch, pauses and a pronunciation dictionary. MP3, WAV, AAC, FLAC and OGG.
- **Speech to text:** audio, video or a microphone recording. Edit the transcript next to its audio, then export TXT, DOCX, SRT, VTT, CSV or JSON.
- **Khmer, free and offline:** the Languages page reads Khmer aloud, transcribes it into text and subtitles, and trims and mixes sound, with nothing to sign up for. Free cloud services are optional.
- **Khmer reading:** numbers, dates, money, times and abbreviations are written out in Khmer words first, and shown before you pay.
- **Voice cloning:** only after the speaker reads a consent statement aloud, in English or Khmer, and passes three checks. One recording is enough, and other people in extra ones are left out. English on your own server, every language with ElevenLabs. Speakers can withdraw at any time.
- **Voice design and voice changer:** describe a new voice, or put a recording in another one (ElevenLabs). Effects such as robot or telephone run on your server.
- **Khmer listening test:** native speakers rate 50 fixed sentences for any Khmer voice.
- **Audio clean-up:** noise, hum, wind, clipping, sharp S sounds, silences and loudness, with measurements before and after.
- **Video maker:** a sound with your picture and a moving waveform becomes an MP4, wide, tall or square.
- **Long results:** speech, sound and video of 10 minutes and more, with no plans, credits or locked features.
- **Projects, media library and voice library** with search (Ctrl K).
- **Model center:** connect providers, and see which languages really work and how each model is licensed.
- **Developer API:** everything above over HTTP, documented at `/api/docs`.
- **Spending control:** every paid job shows its price first, and a monthly limit stops the rest.

## Guides

| | |
|---|---|
| [Installing and deploying](docs/INSTALL.md) | Docker, local development, going live, backups |
| [User guide](docs/USER_GUIDE.md) | Making speech, transcripts and clean audio |
| [Administrator guide](docs/ADMIN_GUIDE.md) | People, settings, models, troubleshooting |
| [Architecture](docs/ARCHITECTURE.md) | How it is built, the database, adding a provider |
| [Models, licenses and costs](docs/MODEL_REGISTRY.md) | What each model can do, may be used for, and costs |
| [Security](docs/SECURITY.md) | What is protected, and what is not yet |
| [Roadmap](docs/ROADMAP.md) | Finished, missing and next, with acceptance criteria |

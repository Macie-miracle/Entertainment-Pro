# Roadmap

Based on the Vocal Expert AI master prompt. A feature counts as finished only when it works for real and a test covers it.

## Finished

**Foundation**
- [x] Architecture, database and migrations
- [x] Accounts, sessions, roles and security log
- [x] Dashboard, projects, media library, search
- [x] Provider integration with automatic choice, fallback, cost estimates and spending limits

**Core Audio MVP**
- [x] Text to speech: long scripts, several speakers, speed, pitch, pauses, styles on supported voices, pronunciation dictionary, 5 formats
- [x] Speech to text: audio, video and recordings, language detection, segment timing, editing, 6 export formats
- [x] Voice library with favorites, waveform player, exports, usage tracking

**Taken early from later phases**
- [x] Audio clean-up with measurements before and after
- [x] Video maker: a sound with a picture or color and a moving waveform, as MP4
- [x] Developer API with keys and a reference
- [x] Administration dashboard

**Khmer and advanced voice** (built, two criteria still open)
- [x] Khmer numbers, dates, money, times and mixed Khmer and English, with a fixed test set
- [x] Voice cloning with verified consent in English or Khmer, from one recording or several, withdrawal by the speaker, and a likeness score
- [x] Voice design from a description, with previews
- [x] Voice changer: ElevenLabs voices, and effects on the server
- [x] Khmer listening test with 50 fixed sentences
- [x] Free Khmer speech, transcription and sound tools on the user's device, with optional free cloud services
- [ ] **A native speaker confirms the readings and the 50 sentences**
- [ ] **Native speakers rate each provider's Khmer voices, and the results are in the register**

## Missing from the finished modules

- **Khmer has not been tested with a live cloud account, nor rated by native speakers.**
- The Khmer tools keep their results in the page until they are downloaded or saved to Media.
- Text to speech: streaming while it is made, batches, voice stability control, whispering, ready-made presets.
- Speech to text: live transcription, word timing in the editor, PDF export, summaries, action items, keywords, translation. Telling speakers apart needs a cloud provider.
- Voices: professional cloning, versions of a voice, changing a voice live or many files at once. Voice design, the voice changer and Khmer cloning have not been tried with a live ElevenLabs account.
- Clean-up: echo removal, separating vocals from music, mastering.
- Accounts: email verification, password reset, two-step, Google and Apple sign-in, export of all personal data.
- The interface is in English only.
- Search looks at the newest 200 transcripts. One person's list shows at most that many.

## Next

Each phase is finished when its criteria are met.

**1. Creative production**
- Music, sound effects and dubbing from licensed models, with the license stored with each file.
- A studio with several tracks, undo, autosave and rendering. The render matches the preview.

**2. Conversational AI**
- AI Copilot: from one instruction to a finished draft, asking before anything paid.
- Agent builder with knowledge bases and live voice, first as a website widget.

**3. Multimedia**
- Images, AI video, avatars and lip sync through providers. Real faces need consent.

**4. Business**
- Plans, credits and invoices through Stripe and PayPal, then ABA Pay and KHQR once a merchant account is approved.
- Teams, organization permissions, Python and JavaScript SDKs, webhooks.

**5. Scale and platforms**
- S3 storage, shared request limits, GPU workers, monitoring.
- Installable web app, then desktop and phone.

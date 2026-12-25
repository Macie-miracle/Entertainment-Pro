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
- [x] Developer API with keys and a reference
- [x] Administration dashboard

## Missing from the finished modules

- **Khmer has not been tested with a live account or rated by native speakers.**
- Text to speech: streaming while it is made, batches, voice stability control, whispering, ready-made presets.
- Speech to text: live transcription, word timing in the editor, PDF export, summaries, action items, keywords, translation. Telling speakers apart needs a cloud provider.
- Clean-up: echo removal, separating vocals from music, mastering.
- Accounts: email verification, password reset, two-step, Google and Apple sign-in, export of all personal data.
- The interface is in English only.
- Search looks at the newest 200 transcripts. One person's list shows at most that many.

## Next

Each phase is finished when its criteria are met.

**1. Khmer and advanced voice**
- Native speakers rate at least 50 Khmer sentences for each provider, and the results are published in the register.
- Khmer numbers, dates and mixed Khmer and English are read correctly in a fixed test set.
- Voice design, voice changing, and cloning. Cloning stays off until the speaker's recorded consent is verified, and withdrawing consent disables the voice at once.

**2. Creative production**
- Music, sound effects and dubbing from licensed models, with the license stored with each file.
- A studio with several tracks, undo, autosave and rendering. The render matches the preview.

**3. Conversational AI**
- AI Copilot: from one instruction to a finished draft, asking before anything paid.
- Agent builder with knowledge bases and live voice, first as a website widget.

**4. Multimedia**
- Images, video, avatars and lip sync through providers. Real faces need consent.

**5. Business**
- Plans, credits and invoices through Stripe and PayPal, then ABA Pay and KHQR once a merchant account is approved.
- Teams, organization permissions, Python and JavaScript SDKs, webhooks.

**6. Scale and platforms**
- S3 storage, shared request limits, GPU workers, monitoring.
- Installable web app, then desktop and phone.

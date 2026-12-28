# User guide

## Khmer, free and offline

Open **Languages**. Nothing to sign up for, and nothing to pay.

- **Read aloud.** Type up to 20,000 characters of Khmer text (about 30 minutes of speech), press **Read aloud**, then play it or download a WAV. **Preview voice** plays a short sample. Long texts take a while, roughly half as long as the finished speech, so keep the page open. The first time, the voice downloads (109 MB).
- **Transcribe.** Import a file or press **Record**, then **Transcribe Khmer**. Correct the text and export TXT or SRT. The first time, the model downloads (282 MB). Recordings can last up to 30 minutes.
- **Edit sound.** Trim, change the volume, and add rain, a bell, thunder, wind, waves or applause. Without a recording, choose a length up to 30 minutes and press **Start empty**.
- **Save to Media** keeps the result in your library, where the other tools, such as the video maker, can use it.

**Ready offline** means it works without internet from then on, also after closing the browser. Use the same browser, and open the app at `localhost` or over https. The microphone is only asked for when you press Record; everything else works without it.

**Free cloud** is optional and only does something when whoever runs the app has set it up. The page names who receives your text or recording. If the service can't be used, the work is done on your device and the page says so.

The free transcriber is a draft, not a finished transcript. It gets words wrong, most often numbers, names and English, so correct the text before you publish it.

## Text to speech

1. Pick the language, then write or paste your script (up to 50,000 characters).
2. Leave the voice on **Automatic**, or choose one yourself.
3. Press **Generate speech** (or Ctrl Enter). If a paid voice is used, the button shows the price first.

You can leave the page while it works. Finished audio is saved to **Media**, and the arrow next to it downloads any format.

**Conversations.** Start a line with a name in brackets and a colon:

```
[Sokha]: Good morning!
[Dara]: Good morning. Shall we start?
```

Each name appears under **Cast**, where you give it a voice. Names are never read aloud.

**A word sounds wrong?** Add it under Settings, Pronunciation. For example: when it says *KHQR*, say it as *K H Q R*.

**Automatic voices.** *Best result* prefers a tested voice over an experimental one, and a free one over a paid one. *Lowest cost* always takes the free one. *On this server only* never sends your text anywhere.

## Speech to text

Drop in audio or video, record yourself, or take a file from your library. Choosing the language yourself is more reliable than detection, especially for short clips.

In the transcript, click a time to hear that moment and type to correct the text. Changes save themselves. **Export** gives you text, Word, subtitles, a spreadsheet or data.

With a cloud provider connected you also get speaker names and can list special words.

## Audio clean-up

The original is never changed. **Reduce gently** keeps full quality and is safe for music. **Isolate the voice** is much stronger but keeps only speech, in mono and with less treble. Compare before and after with the two play buttons.

Pick the loudness for where it will be published: −14 for streaming and social media, −16 for podcasts, −23 for television.

## Video maker

Turn any sound into an MP4: your picture or a plain color, with a moving waveform if you like. It runs on your own server and is free.

1. Upload or record a sound, or take one **From library**, such as speech you generated. From a video, only the sound is used.
2. Add a picture and pick the shape: wide, tall or square. The whole picture is shown, with the background color around it.
3. Press **Make video**. It is as long as the sound, up to 3 hours. Ten minutes take a few minutes to make.

It does not film or draw moving scenes from a description, and it does not add subtitles.

## Voice cloning

Clone your own voice, or that of someone who agrees.

1. Enter the speaker's full name, choose English or Khmer for the statement, and choose where the voice is made. **On this server** is free, private and speaks only English, also when the recordings are in Khmer. **ElevenLabs** speaks every language here, Khmer included, and receives the recordings.
2. The speaker reads the statement on the screen aloud. Record it in the app, or upload a video or voice recording of it, for example one made on a phone. It names them and you, and ends with three words that are new each time. If they go on talking about anything for half a minute, this one recording is enough.
3. If you like, add up to 10 more recordings of the same person: videos, voice messages or calls, in all common formats. Other people in them are left out, and background noise is reduced when it hides the voice.

The voice is made only if the whole statement and its three words were heard, and every recording has the voice of the person who read it. At least 10 seconds of their speech are needed, better 30. If a check fails, the app says which file and why, and you can record again. A video in which the statement is not read can't be used in step 1. A statement is valid for two hours.

Afterwards the app compares the copy with the speaker. Copies made on the server often sound only roughly like the person.

**Copy speaker's link** gives the speaker a page where they can withdraw without an account. When they do, or when you press **Withdraw consent**, the voice stops at once, even in the middle of a job, and its recordings are deleted. Audio you already made stays, so remove it yourself if they ask.

## Voice design

Needs ElevenLabs. Choose gender, age, accent and tone, or write your own description, and listen to the previews. Keep the one you like and it joins your voice library.

## Voice changer

**An effect** runs on the server and is free. The pitch slider keeps the speaker's character; the effects do not. **Another voice** needs ElevenLabs and keeps the words, timing and feeling of the recording. ElevenLabs does not say how well that works for Khmer, so try something short first.

## Khmer

Khmer needs a cloud provider, because no openly licensed model we could check speaks it well enough. In the **Model center**, connect one:

- **Azure AI Speech:** create a Speech resource in the Azure portal, then copy a key and the region.
- **ElevenLabs:** create an API key in your account settings.

**Numbers and abbreviations** are written out in Khmer words before the voice sees them, and the page shows the result. *25/12/2026* is read day first, *10.000៛* is ten thousand riel, and *KHQR* is spelled. If you want something else, add it under Settings, Pronunciation; your own rules come first.

**Khmer listening test.** Native speakers can rate 50 fixed sentences for a voice. An administrator starts a test, everyone on the server can take part, and the voice is not named until you have rated all 50.

Listen to Khmer results before publishing. No native speaker has rated any voice, or checked these sentences and readings, yet.

## Your limit

Settings, **Monthly cloud limit** caps paid work. Prices in the app are estimates; your provider's invoice is what counts.

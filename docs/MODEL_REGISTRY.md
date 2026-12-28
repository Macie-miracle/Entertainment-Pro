# Models, licenses and costs

Checked on December 25, 2026. The app's own list is `backend/app/engines/catalog.py`.

## Models on the server

| Model | Used for | License | Commercial use |
|---|---|---|---|
| Kokoro v1.0 (int8) | English, Chinese, Spanish, French, Hindi, Japanese voices | Apache 2.0 | Yes |
| Piper Thorsten | German | CC0 | Yes |
| Piper Dave | Spanish | CC0 | Yes |
| Piper Dmitri | Russian | CC0 | Yes |
| Piper Siwis | French | CC BY 4.0 | Yes, crediting the SIWIS dataset |
| Piper Vais | Vietnamese | CC BY 4.0 | Yes, crediting the VAIS-1000 dataset |
| Piper News | Indonesian | Not stated by its model card | **Not verified** |
| Piper Kareem | Arabic | Not stated by its model card | **Not verified** |
| Whisper base (int8) | Speech to text | MIT | Yes |
| [Whisper base Khmer](https://huggingface.co/sengtha/whisper-base-khmer), `d7da9b0` | Checking Khmer consent statements | CC BY-SA 4.0 | Yes, crediting sengtha, iAny and the DDD-Cambodia corpus |
| Silero VAD | Finding speech | MIT | Yes |
| GTCRN | Voice isolation | MIT | Yes |
| Pocket TTS (int8) | Voice cloning, English | CC BY 4.0 | Yes, crediting Kyutai. Only with the speaker's consent |
| WeSpeaker ResNet34-LM | Telling speakers apart | CC BY 4.0 | Yes, crediting WeSpeaker and VoxCeleb |

The licenses of the Piper voices and Kokoro were read from the files that come with them. Those of Whisper, Silero, GTCRN and WeSpeaker are the ones their projects publish and do not come with the download.

Left out on purpose: the Hindi Piper voice and Meta's MMS voices, which do not allow commercial use.

**Software to know about:** sherpa-onnx (Apache 2.0) includes eSpeak NG, and Debian's FFmpeg includes x264 and Rubber Band. Those are GPL. Running them on a server for your users is fine; get advice before you give the software itself to others, for example as a desktop app.

## Models on the user's device

The Languages page downloads these from Hugging Face into the browser. The app does not contain or change them.

| Model | Used for | Version | License |
|---|---|---|---|
| [sengtha/khmer-tts-female-v2](https://huggingface.co/sengtha/khmer-tts-female-v2), `khmer_tts_v3.onnx` | Khmer voice | `c6fde51` | CC BY-SA 4.0. Credit the author and the DDD-Cambodia corpus. |
| [sengtha/whisper-base-khmer](https://huggingface.co/sengtha/whisper-base-khmer), ONNX | Khmer transcription | `d7da9b0` | CC BY-SA 4.0. Credit the author, iAny and the DDD-Cambodia corpus. Based on Whisper base (MIT). |

Tested on December 26, 2026, on 4 processor cores:

- **Voice:** "សួស្តី! ការប្រជុំចាប់ផ្តើមនៅម៉ោង ៩ ព្រឹក។" gave 4.5 seconds of sound. The transcriber heard every word back except the number, which it wrote as 54 instead of 9. No native speaker has rated the voice yet.
- **Transcription:** 11 recordings from FLEURS (native speakers, 164 seconds). **33% of the letters were wrong**, from 17% to 53% for each recording; names in Latin letters and digits count against it. The author reports 23% on the whole set. Longer or whole recordings at once did not do better.
- **Speed:** a 21-second recording took about 14 seconds in the browser, including starting the model.

Free cloud services on that page are Azure Speech F0, `gemini-3.8-flash-lite-tts` and the ElevenLabs free plan. **None has been tried with a live key.** Kiri TTS is left out because its API needs a paid plan.

## What was tested

One sentence for each language, spoken by the local voice and transcribed back by Whisper. The score is how much of the text came back the same. This shows that speech is understandable. It does not measure how natural it sounds.

| Language | Voice | Score | In the app |
|---|---|---|---|
| English | Kokoro Alloy | 100% | Ready |
| French | Piper Siwis | 100% | Ready |
| Spanish | Kokoro Dora | 100% | Ready |
| Indonesian | Piper News | 95% | Ready, license not verified |
| Russian | Piper Dmitri | 93% | Ready |
| German | Piper Thorsten | 92% | Ready |
| Chinese | Kokoro Xiaobei | 80%, partly because Whisper answers in traditional characters | Ready |
| Vietnamese | Piper Vais | 79 to 86% | Experimental |
| Japanese, Hindi, Arabic | Kokoro, Kokoro, Piper | Mistakes heard by Whisper | Experimental |
| Khmer | See the models on the user's device | | Languages page |
| Thai, Korean, Malay | None | | Needs a cloud provider |

Speech to text on the server is marked ready for English, French, German, Spanish, Indonesian, Russian and Chinese, and experimental for Japanese, Vietnamese, Arabic, Hindi, Thai, Korean and Malay. Khmer is refused, because plain Whisper base is not usable for it; the Languages page has a model made for Khmer.

Voice isolation was tested with one English sentence in artificial noise at three levels. It improved the signal by 2 to 6 dB. FFmpeg's filter, used for "reduce gently", managed 1 to 3 dB.

**Voice cloning** was tested with built-in voices standing in for people, plus one real recording that comes with the model:

| What was compared | Likeness, from -1 to 1 |
|---|---|
| Two recordings of the same voice, 11 pairs | 0.78 to 0.92 |
| Recordings of different voices | 0.39 at most |
| Limit used to accept a statement | 0.55 |
| The copy and the voice it was made from, 7 voices | 0.13 to 0.58 |

| Pieces of 3 seconds of one Khmer speaker, 28 speakers from FLEURS | 0.65 or more in 99 of 100 |
| The same pieces and a speaker of the other gender | 0.31 at most |
| Limit used to keep a piece of a recording | 0.45 |

**Finding the statement** (December 28, 2026). Built-in voices read it, with changed pitch and some noise for Khmer; no real person has read it yet.

- Digits read one by one came back wrong in 4 of 4 Khmer statements, so the code is three common words now. With the final limits, all three were heard in 44 of 44 Khmer readings and in 10 of 10 English statements.
- The statement itself matched 0.72 to 0.94. Other English speech reached 0.46 at most and other Khmer speech 0.25; the limit is 0.6. Spanish and French voices reading the English text were often refused, so people with a strong accent should read the Khmer one if they can.

So the consent check separates speakers clearly, while the copies themselves are understandable but often only roughly alike. The best score came from the real recording. The app shows the likeness for each clone and marks them experimental.

**Khmer reading** is checked by a fixed set of 40 written forms. They were written without a native speaker and still need one to confirm them.

**Khmer listening results:** none yet. Add a row for each voice when native speakers have rated all 50 sentences.

**Speed** on the 4-core machine used for development: Piper voices are about 15 times faster than real time. Kokoro takes about as long as the audio lasts. Transcription is about 6 times faster than real time.

## Cloud providers

| | Azure AI Speech | ElevenLabs |
|---|---|---|
| Models | Neural voices, fast transcription | `eleven_v4`, `scribe_v3`, `eleven_ttv_v4` (design), `eleven_voice_changer_v2`, instant cloning |
| Khmer | Speech and transcription | Speech and transcription |
| Text to speech, for 1,000 characters | about $0.016 | $0.08 |
| Speech to text, for one hour | about $0.36 | $0.20 |
| Voice changer, for one minute | | $0.12 |
| Voice design | | No published price. Counted as the preview text, three times |
| Tested here | Requests and answers checked against the documentation, **not with a live account** | The same |

ElevenLabs prices are from its price page. Azure's page did not show amounts when checked, so those are common list prices; confirm them for your region. Both are set at the top of each engine file. Azure lists 500,000 free characters and 5 free hours a month.

ElevenLabs lists Khmer for `eleven_v4`. For voice design it points to the same list, and for the voice changer it only says "multilingual". Clones that were not made in this app are hidden, because there is no proof of consent for them.

## What it costs to run

- **On your server:** only the server. 4 processor cores, 8 GB of memory and 50 GB of disk suit a small team. No GPU is needed.
- **Khmer example:** a 60-second advert is roughly 900 characters, so about $0.015 with Azure or $0.07 with ElevenLabs. A 10-hour audiobook, around 540,000 characters, is about $9 or $43.

Those lengths are rough guesses. Khmer uses more characters for a second of speech than English does, so go by the price the app shows.

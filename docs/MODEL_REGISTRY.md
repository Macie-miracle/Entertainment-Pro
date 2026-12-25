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
| Silero VAD | Finding speech | MIT | Yes |
| GTCRN | Voice isolation | MIT | Yes |
| Pocket TTS (int8) | Voice cloning, English | CC BY 4.0 | Yes, crediting Kyutai. Only with the speaker's consent |
| WeSpeaker ResNet34-LM | Telling speakers apart | CC BY 4.0 | Yes, crediting WeSpeaker and VoxCeleb |

The licenses of the Piper voices and Kokoro were read from the files that come with them. Those of Whisper, Silero, GTCRN and WeSpeaker are the ones their projects publish and do not come with the download.

Left out on purpose: the Hindi Piper voice and Meta's MMS voices, which do not allow commercial use.

**Software to know about:** sherpa-onnx (Apache 2.0) includes eSpeak NG, and Debian's FFmpeg includes x264 and Rubber Band. Those are GPL. Running them on a server for your users is fine; get advice before you give the software itself to others, for example as a desktop app.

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
| Khmer, Thai, Korean, Malay | None | | Needs a cloud provider |

Speech to text on the server is marked ready for English, French, German, Spanish, Indonesian, Russian and Chinese, and experimental for Japanese, Vietnamese, Arabic, Hindi, Thai, Korean and Malay. Khmer is refused, because Whisper base is not usable for it.

Voice isolation was tested with one English sentence in artificial noise at three levels. It improved the signal by 2 to 6 dB. FFmpeg's filter, used for "reduce gently", managed 1 to 3 dB.

**Voice cloning** was tested with built-in voices standing in for people, plus one real recording that comes with the model:

| What was compared | Likeness, from -1 to 1 |
|---|---|
| Two recordings of the same voice, 11 pairs | 0.78 to 0.92 |
| Recordings of different voices | 0.39 at most |
| Limit used to accept a statement | 0.55 |
| The copy and the voice it was made from, 7 voices | 0.13 to 0.58 |

So the consent check separates speakers clearly, while the copies themselves are understandable but often only roughly alike. The best score came from the real recording. The app shows the likeness for each clone and marks them experimental.

**Khmer reading** is checked by a fixed set of 40 written forms. They were written without a native speaker and still need one to confirm them.

**Khmer listening results:** none yet. Add a row for each voice when native speakers have rated all 50 sentences.

**A Khmer model to try next:** Zio TTS (CC BY-SA 4.0) could give a free Khmer voice on the server. Its author calls it understandable with some mistakes. It is on Hugging Face, which could not be reached from where this was built, so it is neither tested nor included.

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

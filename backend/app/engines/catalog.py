"""The local model packs: where they come from, what they can do, and how they are licensed.

A language is only "supported" when a sentence synthesised here was transcribed back correctly
(docs/MODEL_REGISTRY.md has the results). Packs whose license forbids commercial use are left out.
"""

from dataclasses import dataclass

from .base import Status

_TTS = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
_ASR = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"


@dataclass(frozen=True)
class Pack:
    id: str
    url: str
    sha256: str
    size_mb: int
    purpose: str
    license: str
    languages: tuple[str, ...]
    commercial_use: str  # yes | attribution | unverified
    # Packs that are published as loose files, as (name, sha256). The url is then the folder they are in.
    files: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PiperVoice:
    pack: Pack
    name: str
    locale: str
    gender: str


def _piper(key: str, name: str, gender: str, license: str, commercial: str, sha: str) -> PiperVoice:
    dirname = f"vits-piper-{key}-medium"
    locale = key.split("-")[0].replace("_", "-")
    pack = Pack(dirname, f"{_TTS}{dirname}.tar.bz2", sha, 64, "Text-to-speech", license, (locale[:2],), commercial)
    return PiperVoice(pack, name, locale, gender)


PIPER = [
    _piper("fr_FR-siwis", "Siwis", "female", "CC BY 4.0", "attribution",
           "375909aa30842b3a4efa10b1beb1d761af792960ae6873b4d53889f96c66195b"),
    _piper("de_DE-thorsten", "Thorsten", "male", "CC0", "yes",
           "50487d9c95fdf2191f31d2588569381063ba1591dcd4c7d4bdd30f12b2191714"),
    _piper("es_ES-davefx", "Dave", "male", "CC0", "yes",
           "a3f6beb54a9cb893279f72978a22f807a4d9fc9c7848157b524d5cc7b7f58b22"),
    _piper("ru_RU-dmitri", "Dmitri", "male", "CC0", "yes",
           "c86d0803737de13d441923ff3b3f309482fab8d7af3ec85949942809eb9a3660"),
    _piper("vi_VN-vais1000", "Vais", "female", "CC BY 4.0", "attribution",
           "fa1367710767d36ed5cf13b4a449e20c35ffd12791c2e47c2e64142bfa55551a"),
    _piper("id_ID-news_tts", "News", "unspecified", "Not stated by the model card", "unverified",
           "634b0169fe41c368e9fafe128f30647f9e0301e852ce503cd78146db524f1f12"),
    _piper("ar_JO-kareem", "Kareem", "male", "Not stated by the model card", "unverified",
           "9ebbcea30e0fbd588f7b2cb45ee897d6aeb1bf5791cbc037a7b5a3f641e3dbce"),
]  # fmt: skip

KOKORO = Pack(
    "kokoro-int8-multi-lang-v1_0", _TTS + "kokoro-int8-multi-lang-v1_0.tar.bz2",
    "986f8279096a8feeba7debbb229c9d878cb52caed46ad53279b2a0557bf121d7", 126, "Text-to-speech", "Apache 2.0",
    ("en", "zh", "es", "fr", "hi", "ja"), "yes",
)  # fmt: skip
WHISPER = Pack(
    "sherpa-onnx-whisper-base", _ASR + "sherpa-onnx-whisper-base.tar.bz2",
    "911b2083efd7c0dca2ac3b358b75222660dc09fb716d64fbfc417ba6c99ff3de", 198, "Speech-to-text", "MIT",
    ("en", "fr", "de", "es", "id", "ru", "zh", "ja", "vi", "ar", "hi", "th", "ko", "ms"), "yes",
)  # fmt: skip
VAD = Pack(
    "silero_vad.onnx", _ASR + "silero_vad.onnx",
    "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6", 1, "Voice activity detection", "MIT",
    (), "yes",
)  # fmt: skip
DENOISER = Pack(
    "gtcrn_simple.onnx",
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/gtcrn_simple.onnx",
    "e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534",
    1,
    "Voice isolation",
    "MIT",
    (),
    "yes",
)
POCKET = Pack(
    "sherpa-onnx-pocket-tts-int8-2026-01-26", _TTS + "sherpa-onnx-pocket-tts-int8-2026-01-26.tar.bz2",
    "f4da7c7bd465f7b91e89191487fe90504396a51d6f0bcf94d0787633e2657293", 94, "Voice cloning", "CC BY 4.0",
    ("en",), "attribution",
)  # fmt: skip
SPEAKER = Pack(
    "wespeaker_en_voxceleb_resnet34_LM.onnx",
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx",
    "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b", 25, "Recognizing a speaker", "CC BY 4.0",
    (), "attribution",
)  # fmt: skip
WHISPER_KHMER = Pack(
    "whisper-base-khmer",
    "https://huggingface.co/sengtha/whisper-base-khmer/resolve/d7da9b014bec98f34074c627ee4a75421460148c/",
    "", 295, "Checking Khmer consent statements", "CC BY-SA 4.0", ("km",), "attribution",
    files=(
        ("tokenizer.json", "7b469ff15eb7816315aa45eec391f5943d639b9d73d110f5c003df5192fd54e3"),
        ("onnx/encoder_model.onnx", "85d50f3c648c051435ffaed70eac49aa28c3a629bed9136265ac192b4fde6e2d"),
        ("onnx/decoder_model_merged.onnx", "c0d415e63955fa8a9a017aa2b63baa007c835abab33eaa5d322e1974f8aa9cf3"),
    ),
)  # fmt: skip
PACKS = [KOKORO, *(v.pack for v in PIPER), WHISPER, WHISPER_KHMER, VAD, DENOISER, POCKET, SPEAKER]

# Speaker order inside the Kokoro model file. First letter: language. Second letter: gender.
KOKORO_SPEAKERS = (
    "af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky am_adam "
    "am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck am_santa bf_alice bf_emma bf_isabella bf_lily "
    "bm_daniel bm_fable bm_george bm_lewis ef_dora em_alex ff_siwis hf_alpha hf_beta hm_omega hm_psi if_sara "
    "im_nicola jf_alpha jf_gongitsune jf_nezumi jf_tebukuro jm_kumo pf_dora pm_alex pm_santa zf_xiaobei "
    "zf_xiaoni zf_xiaoxiao zf_xiaoyi zm_yunjian zm_yunxi zm_yunxia zm_yunyang em_santa"
).split()
KOKORO_LOCALES: dict[str, tuple[str, Status]] = {
    "a": ("en-US", "supported"), "b": ("en-GB", "supported"), "z": ("zh-CN", "supported"),
    "e": ("es-ES", "supported"), "f": ("fr-FR", "supported"),
    "h": ("hi-IN", "experimental"), "j": ("ja-JP", "experimental"),
}  # fmt: skip

LOCAL_TTS_EXPERIMENTAL = {"ar", "vi"}
LOCAL_STT: dict[str, Status] = {
    **dict.fromkeys(("en", "fr", "de", "es", "id", "ru", "zh"), "supported"),
    **dict.fromkeys(("ja", "vi", "ar", "hi", "th", "ko", "ms"), "experimental"),
}

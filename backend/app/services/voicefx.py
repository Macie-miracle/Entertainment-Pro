"""Voice effects made with FFmpeg. They change how a recording sounds, not who seems to be speaking."""

EFFECTS: dict[str, list[str]] = {
    "deeper": ["rubberband=pitch=0.84"],
    "higher": ["rubberband=pitch=1.19"],
    "giant": ["rubberband=pitch=0.67", "bass=g=5:f=110"],
    "cartoon": ["rubberband=pitch=1.55"],
    "robot": ["afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75"],
    "phone": ["highpass=f=300:poles=2", "lowpass=f=3400:poles=2", "acompressor=threshold=-20dB:ratio=6:makeup=3"],
    "hall": ["aecho=0.8:0.85:60|110|180:0.35|0.25|0.15"],
}


def build_filters(effect: str | None, pitch: float) -> str:
    chain = list(EFFECTS[effect]) if effect else []
    if pitch:
        # Keeping the formants makes the same person sound higher or lower instead of smaller or bigger.
        chain.append(f"rubberband=pitch={2 ** (pitch / 12):.6f}:formant=preserved")
    chain.append("alimiter=limit=0.97:level=false")
    return ",".join(chain)

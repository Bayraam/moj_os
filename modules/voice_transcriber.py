import os
import subprocess
import tempfile
from pathlib import Path
import av
from faster_whisper import WhisperModel

_ORIG_AV_OPEN = av.open


def _patched_av_open(*args, **kwargs):
    kwargs.pop("metadata_errors", None)
    return _ORIG_AV_OPEN(*args, **kwargs)


av.open = _patched_av_open

_MODEL: WhisperModel | None = None
_MODEL_NAME: str | None = None


def _get_model() -> WhisperModel:
    global _MODEL, _MODEL_NAME
    model_name = (os.getenv("WHISPER_MODEL") or "small").strip()
    if _MODEL is None or _MODEL_NAME != model_name:
        _MODEL = WhisperModel(model_name, device="cpu", compute_type="int8")
        _MODEL_NAME = model_name
    return _MODEL


def transcribe_audio(audio_path: Path, language: str | None = "bs") -> str:
    model = _get_model()
    env_lang = os.getenv("WHISPER_LANGUAGE")
    if env_lang is not None:
        cleaned = env_lang.strip().lower()
        language = None if cleaned in ("", "auto", "none") else cleaned

    with tempfile.NamedTemporaryFile(suffix="_16k.wav", delete=False) as tmp:
        wav_path = Path(tmp.name)

    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(audio_path),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-sample_fmt",
                "s16",
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                str(wav_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        segments, _ = model.transcribe(
            str(wav_path),
            language=language,
            beam_size=5,
            best_of=5,
            temperature=0.0,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            initial_prompt="Bilješke, troškovi, obaveze, KM, račun, laptop, parfem, kupiti.",
        )
        return " ".join(seg.text.strip() for seg in segments).strip()
    finally:
        wav_path.unlink(missing_ok=True)

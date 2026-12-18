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


def _get_model() -> WhisperModel:
    global _MODEL
    if _MODEL is None:
        _MODEL = WhisperModel("medium", device="cpu", compute_type="int8")
    return _MODEL


def transcribe_audio(audio_path: Path, language: str = "bs") -> str:
    model = _get_model()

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
                str(wav_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        segments, _ = model.transcribe(
            str(wav_path),
            language=language,
            vad_filter=True,
            initial_prompt="Lične bilješke, troškovi i podsjetnici na bosanskom i hrvatskom jeziku.",
        )
        return " ".join(seg.text.strip() for seg in segments).strip()
    finally:
        wav_path.unlink(missing_ok=True)

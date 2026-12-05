"""Audio/video -> 16 kHz mono WAV -> transcript.

Works for both audio files (mp3, m4a, wav...) and video files (mp4, mkv, webm...): the video
picture is ignored and only the first audio track is used.
"""
import gc
import json
import os
import subprocess
from pathlib import Path


def _find_tool(name: str) -> str:
    """Find a working ffmpeg / ffprobe on PATH."""
    filename = f"{name}.exe" if os.name == "nt" else name
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(folder) / filename
        if candidate.is_file():
            try:
                subprocess.run([str(candidate), "-version"], check=True, capture_output=True, text=True)
                return str(candidate)
            except (OSError, subprocess.CalledProcessError):
                continue
    raise RuntimeError(f"No working {name} installation found.")


def check_ffmpeg() -> str:
    return _find_tool("ffmpeg")


def check_ffprobe() -> str:
    return _find_tool("ffprobe")


def get_audio_info(input_file) -> dict:
    """Basic facts about an audio file (duration, size, format...)."""
    command = [
        check_ffprobe(), "-v", "error",
        "-show_entries", "format=duration,size,format_name:stream=sample_rate,channels",
        "-of", "json", str(input_file),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    data = json.loads(result.stdout)
    audio_stream = next((s for s in data.get("streams", []) if "sample_rate" in s), {})
    return {
        "duration_seconds": float(data["format"]["duration"]),
        "size_mb": round(int(data["format"]["size"]) / (1024 * 1024), 2),
        "format": data["format"]["format_name"],
        "sample_rate": audio_stream.get("sample_rate"),
        "channels": audio_stream.get("channels"),
    }


def convert_to_wav(input_file, output_file):
    """Extract the audio of an audio OR video file as 16 kHz mono WAV (what Whisper expects).

    -vn            ignore the video picture completely (no slow video decoding)
    -map 0:a:0     use the first audio track; fails clearly if the file has none
    """
    command = [
        check_ffmpeg(),
        "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", str(input_file),
        "-vn", "-map", "0:a:0",
        "-ac", "1", "-ar", "16000",
        "-y", str(output_file),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)
    return output_file


def transcribe_fast(wav_path, model_name: str = "base", language: str | None = None, on_progress=None) -> str:
    """Transcribe with faster-whisper (CTranslate2, int8 on CPU).

    Same Whisper models as the original `openai-whisper`, but it runs faster and uses much less
    memory. Settings chosen for lectures:
      beam_size=1                       fastest decoding, tiny accuracy cost
      vad_filter=True                   skips silence / pauses instead of decoding them
      condition_on_previous_text=False  avoids the model getting stuck repeating a phrase
    `on_progress(fraction)` is called as segments finish, so the UI can show a real progress bar.
    """
    from faster_whisper import WhisperModel

    model = WhisperModel(
        model_name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4,
    )
    try:
        segments, info = model.transcribe(
            str(wav_path),
            language=language or None,        # None = auto-detect; "en" skips detection
            beam_size=1,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            condition_on_previous_text=False,
        )
        total = float(getattr(info, "duration", 0) or 0)
        parts = []
        for seg in segments:                  # `segments` is a generator: work happens here
            text = seg.text.strip()
            if text:
                parts.append(text)
            if on_progress and total:
                on_progress(min(seg.end / total, 1.0))
        if on_progress:
            on_progress(1.0)
        return " ".join(parts).strip()
    finally:
        del model
        gc.collect()


def transcribe_audio(input_file, model):
    """Old path: transcribe with an already-loaded openai-whisper model (kept as a fallback)."""
    result = model.transcribe(str(input_file))
    return result["text"].strip()

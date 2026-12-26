"""Offline, Edge Neural, and OpenAI-compatible electronic-voice clients."""
from __future__ import annotations

import asyncio
import base64
import ctypes
import json
import os
import subprocess
import sys
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path


class TTSError(RuntimeError):
    pass


@dataclass(frozen=True)
class TTSConfig:
    provider: str = "none"
    endpoint: str = ""
    model: str = ""
    voice: str = ""
    api_key: str = ""
    speed: float = 1.0
    timeout: float = 120.0

    @classmethod
    def from_values(
        cls,
        provider: str = "none",
        *,
        endpoint: str | None = None,
        model: str | None = None,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> "TTSConfig":
        provider = (provider or "none").lower()
        if provider not in {"none", "local", "cloud", "offline", "edge"}:
            raise TTSError(f"unsupported TTS provider: {provider}")
        if provider == "none":
            return cls()
        if provider == "offline":
            return cls(
                provider=provider,
                model=model or "espeak-ng-1.52",
                voice=voice or "cmn+f3",
                speed=max(0.5, min(float(speed), 2.0)),
            )
        if provider == "edge":
            return cls(
                provider=provider,
                model=model or "edge-neural-readaloud",
                voice=voice or "zh-CN-YunxiNeural",
                speed=max(0.5, min(float(speed), 2.0)),
            )
        prefix = "AUTOCLIP_LOCAL_TTS" if provider == "local" else "AUTOCLIP_CLOUD_TTS"
        resolved_endpoint = endpoint or os.environ.get(f"{prefix}_ENDPOINT", "")
        if provider == "local" and not resolved_endpoint:
            resolved_endpoint = "http://127.0.0.1:9880/v1/audio/speech"
        if not resolved_endpoint:
            raise TTSError(f"{prefix}_ENDPOINT is required")
        return cls(
            provider=provider,
            endpoint=resolved_endpoint,
            model=model or os.environ.get(f"{prefix}_MODEL", "cosyvoice2" if provider == "local" else "tts-1"),
            voice=voice or os.environ.get(f"{prefix}_VOICE", "中文女声"),
            api_key=os.environ.get(f"{prefix}_API_KEY", ""),
            speed=max(0.5, min(float(speed), 2.0)),
        )


def _decode_audio_response(body: bytes, content_type: str) -> bytes:
    if "json" not in content_type.lower():
        return body
    payload = json.loads(body.decode("utf-8"))
    encoded = payload.get("audio") or payload.get("data")
    if isinstance(encoded, dict):
        encoded = encoded.get("audio") or encoded.get("data")
    if not isinstance(encoded, str):
        raise TTSError("TTS JSON response does not contain base64 audio/data")
    return base64.b64decode(encoded)


def probe_audio_duration(path: str | Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if result.returncode != 0:
        raise TTSError(f"ffprobe rejected TTS audio: {result.stderr[-500:]}")
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise TTSError(f"invalid TTS duration: {result.stdout!r}") from exc
    if duration <= 0.05:
        raise TTSError(f"TTS audio is empty: {duration}s")
    return duration


def _synthesize_offline_espeak(text: str, output_path: Path, config: TTSConfig) -> None:
    vendor = Path(__file__).resolve().parent / ".vendor" / "reference_audio_tools"
    if str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    try:
        import espeakng_loader
    except ImportError as exc:
        raise TTSError("offline TTS requires project-local espeakng-loader") from exc
    espeakng_loader.make_library_available()
    library = espeakng_loader.load_library()
    if library is None:
        raise TTSError("failed to load project-local eSpeak NG library")

    library.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    library.espeak_Initialize.restype = ctypes.c_int
    library.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
    library.espeak_SetVoiceByName.restype = ctypes.c_int
    library.espeak_SetParameter.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
    library.espeak_SetParameter.restype = ctypes.c_int
    callback_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)
    library.espeak_SetSynthCallback.argtypes = [callback_type]
    library.espeak_SetSynthCallback.restype = None
    library.espeak_Synth.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint), ctypes.c_void_p]
    library.espeak_Synth.restype = ctypes.c_int
    library.espeak_Synchronize.restype = ctypes.c_int

    chunks: list[bytes] = []

    @callback_type
    def receive_audio(samples: ctypes.POINTER(ctypes.c_short), sample_count: int, _events: ctypes.c_void_p) -> int:
        if sample_count > 0:
            chunks.append(ctypes.string_at(samples, sample_count * ctypes.sizeof(ctypes.c_short)))
        return 0

    sample_rate = library.espeak_Initialize(1, 0, espeakng_loader.get_data_path().encode("utf-8"), 0)
    if sample_rate <= 0:
        raise TTSError(f"eSpeak NG initialization failed: {sample_rate}")
    if library.espeak_SetVoiceByName(config.voice.encode("utf-8")) != 0:
        raise TTSError(f"eSpeak NG voice is unavailable: {config.voice}")
    library.espeak_SetParameter(1, round(175 * config.speed), 0)
    library.espeak_SetParameter(2, 100, 0)
    library.espeak_SetParameter(3, 48, 0)
    library.espeak_SetSynthCallback(receive_audio)
    encoded = text.encode("utf-8") + b"\0"
    text_buffer = ctypes.create_string_buffer(encoded)
    unique_id = ctypes.c_uint(0)
    result = library.espeak_Synth(text_buffer, len(encoded), 0, 0, 0, 1 | 0x1000, ctypes.byref(unique_id), None)
    if result != 0:
        raise TTSError(f"eSpeak NG synthesis failed: {result}")
    if library.espeak_Synchronize() != 0 or not chunks:
        raise TTSError("eSpeak NG returned no audio")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(b"".join(chunks))


def _synthesize_edge_neural(text: str, output_path: Path, config: TTSConfig) -> None:
    vendor = Path(__file__).resolve().parent / ".vendor" / "reference_audio_tools"
    if str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    try:
        import edge_tts
    except ImportError as exc:
        raise TTSError("Edge Neural TTS requires project-local edge-tts") from exc
    rate_percent = round((config.speed - 1.0) * 100)
    rate = f"{rate_percent:+d}%"
    pitch = os.environ.get("AUTOCLIP_EDGE_TTS_PITCH", "+0Hz")
    volume = os.environ.get("AUTOCLIP_EDGE_TTS_VOLUME", "+0%")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        asyncio.run(edge_tts.Communicate(text, config.voice, rate=rate, pitch=pitch, volume=volume).save(str(output_path)))
    except Exception as exc:
        raise TTSError(f"edge TTS request failed: {exc}") from exc


def synthesize_speech(text: str, output_path: str | Path, config: TTSConfig) -> dict:
    if config.provider == "none":
        raise TTSError("TTS provider is none")
    text = " ".join(text.split())
    if not text:
        raise TTSError("TTS text is empty")
    output_path = Path(output_path)
    if config.provider == "offline":
        _synthesize_offline_espeak(text, output_path, config)
        duration = probe_audio_duration(output_path)
        return {
            "provider": config.provider,
            "model": config.model,
            "voice": config.voice,
            "duration": duration,
            "text": text,
            "path": str(output_path),
        }
    if config.provider == "edge":
        _synthesize_edge_neural(text, output_path, config)
        duration = probe_audio_duration(output_path)
        return {
            "provider": config.provider,
            "model": config.model,
            "voice": config.voice,
            "duration": duration,
            "text": text,
            "path": str(output_path),
        }
    payload = {
        "model": config.model,
        "voice": config.voice,
        "input": text,
        "response_format": "wav",
        "speed": config.speed,
    }
    headers = {"Content-Type": "application/json", "Accept": "audio/*, application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    request = urllib.request.Request(
        config.endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=config.timeout) as response:
            body = response.read()
            content_type = response.headers.get("Content-Type", "application/octet-stream")
    except Exception as exc:
        raise TTSError(f"{config.provider} TTS request failed: {exc}") from exc
    audio = _decode_audio_response(body, content_type)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(audio)
    if output_path.stat().st_size < 128:
        raise TTSError(f"TTS response is too small: {output_path.stat().st_size} bytes")
    duration = probe_audio_duration(output_path)
    return {
        "provider": config.provider,
        "model": config.model,
        "voice": config.voice,
        "duration": duration,
        "text": text,
        "path": str(output_path),
    }

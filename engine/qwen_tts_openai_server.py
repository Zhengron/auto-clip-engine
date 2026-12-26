"""OpenAI-compatible local speech endpoint for an existing Qwen3-TTS clone model."""
from __future__ import annotations

import argparse
import io
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class SpeechRequest(BaseModel):
    model: str | None = None
    voice: str | None = None
    input: str
    response_format: str = "wav"
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


@dataclass(frozen=True)
class ServerConfig:
    model_path: Path
    ref_audio: Path
    ref_text: str | None
    language: str = "Chinese"
    x_vector_only: bool = False
    max_new_tokens: int | None = None


def _wav_bytes(audio: Any, sample_rate: int) -> bytes:
    import numpy as np

    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    if samples.size == 0 or sample_rate <= 0:
        raise ValueError("Qwen-TTS returned empty audio")
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(pcm.tobytes())
    return output.getvalue()


def _normalized_text(value: str) -> str:
    text = " ".join(str(value).split())
    if not text:
        raise ValueError("input text is empty")
    if len(text) > 1000:
        raise ValueError("input text exceeds 1000 characters")
    return text


def create_app(model: Any, voice_prompt: Any, config: ServerConfig):
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import Response

    app = FastAPI(title="Qwen3-TTS local speech adapter", version="1.0")
    inference_lock = threading.Lock()

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "provider": "qwen3-tts-local",
            "model": str(config.model_path),
            "mode": "voice_clone",
            "language": config.language,
        }

    @app.post("/v1/audio/speech")
    def speech(request: SpeechRequest) -> Response:
        try:
            text = _normalized_text(request.input)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if request.response_format.lower() != "wav":
            raise HTTPException(status_code=400, detail="only response_format=wav is supported")
        if abs(request.speed - 1.0) > 0.001:
            raise HTTPException(status_code=400, detail="Qwen local adapter currently requires speed=1.0")
        generation: dict[str, Any] = {
            "text": text,
            "language": config.language,
            "voice_clone_prompt": voice_prompt,
            "non_streaming_mode": True,
        }
        if config.max_new_tokens is not None:
            generation["max_new_tokens"] = config.max_new_tokens
        try:
            with inference_lock:
                audio_list, sample_rate = model.generate_voice_clone(**generation)
            body = _wav_bytes(audio_list[0], int(sample_rate))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Qwen-TTS inference failed: {exc}") from exc
        return Response(content=body, media_type="audio/wav")

    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve Qwen3-TTS voice cloning through /v1/audio/speech")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--ref-audio", type=Path, required=True)
    parser.add_argument("--ref-text")
    parser.add_argument("--x-vector-only", action="store_true")
    parser.add_argument("--language", default="Chinese")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--dtype", choices=["bfloat16", "float16", "float32"], default="bfloat16")
    parser.add_argument("--max-new-tokens", type=int)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9880)
    args = parser.parse_args()

    if not args.model.is_dir():
        parser.error(f"model directory does not exist: {args.model}")
    if not args.ref_audio.is_file():
        parser.error(f"reference audio does not exist: {args.ref_audio}")
    if not args.ref_text and not args.x_vector_only:
        parser.error("--ref-text is required unless --x-vector-only is selected")

    import torch
    import uvicorn
    from qwen_tts import Qwen3TTSModel

    dtype = getattr(torch, args.dtype)
    model = Qwen3TTSModel.from_pretrained(str(args.model), device_map=args.device, dtype=dtype)
    voice_prompt = model.create_voice_clone_prompt(
        ref_audio=str(args.ref_audio),
        ref_text=args.ref_text,
        x_vector_only_mode=args.x_vector_only,
    )
    config = ServerConfig(
        model_path=args.model,
        ref_audio=args.ref_audio,
        ref_text=args.ref_text,
        language=args.language,
        x_vector_only=args.x_vector_only,
        max_new_tokens=args.max_new_tokens,
    )
    uvicorn.run(create_app(model, voice_prompt, config), host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

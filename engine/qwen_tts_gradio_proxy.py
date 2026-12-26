"""Expose a running Qwen3-TTS Gradio clone model as /v1/audio/speech."""
from __future__ import annotations

import argparse
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response

from qwen_tts_openai_server import SpeechRequest, _normalized_text


def create_proxy_app(
    client: Any,
    handle_file: Any,
    ref_audio: Path,
    ref_text: str | None,
    gradio_url: str,
    x_vector_only: bool = False,
) -> FastAPI:
    if not ref_audio.is_file():
        raise FileNotFoundError(ref_audio)
    prompt_result = client.predict(
        ref_aud=handle_file(str(ref_audio)),
        ref_txt=ref_text or "",
        use_xvec=x_vector_only,
        api_name="/save_prompt",
    )
    prompt_file = Path(str(prompt_result[0]))
    if not prompt_file.is_file():
        raise RuntimeError(f"Qwen Gradio did not return a reusable voice prompt: {prompt_result}")

    app = FastAPI(title="Qwen3-TTS Gradio OpenAI proxy", version="1.0")
    inference_lock = threading.Lock()

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "provider": "qwen3-tts-gradio-proxy",
            "upstream": gradio_url,
            "mode": "voice_clone_prompt",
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
            raise HTTPException(status_code=400, detail="Qwen local proxy currently requires speed=1.0")
        try:
            with inference_lock:
                result = client.predict(
                    file_obj=handle_file(str(prompt_file)),
                    text=text,
                    lang_disp="Chinese",
                    api_name="/load_prompt_and_gen",
                )
            output = Path(str(result[0]))
            body = output.read_bytes()
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Qwen Gradio inference failed: {exc}") from exc
        if len(body) < 128 or not body.startswith(b"RIFF"):
            raise HTTPException(status_code=502, detail="Qwen Gradio returned invalid WAV audio")
        return Response(content=body, media_type="audio/wav")

    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="Proxy Qwen3-TTS Gradio through an OpenAI-compatible speech endpoint")
    parser.add_argument("--gradio-url", default="http://127.0.0.1:8000")
    parser.add_argument("--ref-audio", type=Path, required=True)
    parser.add_argument("--ref-text")
    parser.add_argument("--x-vector-only", action="store_true")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9880)
    args = parser.parse_args()

    import uvicorn
    from gradio_client import Client, handle_file

    client = Client(args.gradio_url)
    if not args.ref_text and not args.x_vector_only:
        parser.error("--ref-text is required unless --x-vector-only is selected")
    app = create_proxy_app(client, handle_file, args.ref_audio, args.ref_text, args.gradio_url, args.x_vector_only)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Contract tests for the lightweight Qwen Gradio proxy."""
from __future__ import annotations

import tempfile
import wave
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from qwen_tts_gradio_proxy import create_proxy_app


def write_wav(path: Path) -> None:
    samples = (np.sin(np.linspace(0, 30, 2400)) * 3000).astype(np.int16)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(samples.tobytes())


class FakeClient:
    def __init__(self, prompt: Path, output: Path, invalid: bool = False):
        self.prompt = prompt
        self.output = output
        self.invalid = invalid
        self.calls = []

    def predict(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs["api_name"] == "/save_prompt":
            return str(self.prompt), "saved"
        if self.invalid:
            self.output.write_bytes(b"invalid")
        return str(self.output), "finished"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="qwen_proxy_test_") as temporary:
        root = Path(temporary)
        reference = root / "reference.wav"
        prompt = root / "voice.prompt"
        output = root / "output.wav"
        write_wav(reference)
        prompt.write_bytes(b"prompt")
        write_wav(output)
        client = FakeClient(prompt, output)
        app = create_proxy_app(client, lambda value: value, reference, None, "http://127.0.0.1:8000", True)
        api = TestClient(app)
        if api.get("/health").status_code != 200:
            raise AssertionError("proxy health check failed")
        response = api.post("/v1/audio/speech", json={"input": " 本地 配音 ", "speed": 1.0, "response_format": "wav"})
        if response.status_code != 200 or not response.content.startswith(b"RIFF"):
            raise AssertionError(response.text)
        if client.calls[-1]["api_name"] != "/load_prompt_and_gen" or client.calls[-1]["text"] != "本地 配音":
            raise AssertionError(client.calls)
        if not client.calls[0]["use_xvec"] or client.calls[0]["ref_txt"] != "":
            raise AssertionError("x-vector prompt configuration was not forwarded")
        for payload in (
            {"input": " ", "speed": 1.0},
            {"input": "测试", "speed": 1.1},
            {"input": "测试", "speed": 1.0, "response_format": "mp3"},
        ):
            if api.post("/v1/audio/speech", json=payload).status_code != 400:
                raise AssertionError(payload)
        invalid = TestClient(create_proxy_app(FakeClient(prompt, output, invalid=True), lambda value: value, reference, "参考文本", "local"))
        if invalid.post("/v1/audio/speech", json={"input": "测试", "speed": 1.0}).status_code != 502:
            raise AssertionError("invalid upstream audio must fail")
    print("qwen_tts_gradio_proxy: API contract passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

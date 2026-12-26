from app.gateway.router import ASRResult


class LocalASRBackend:
    def __init__(self):
        self.model = None

    def transcribe(self, audio_path: str) -> ASRResult:
        # Stub: loads faster-whisper lazily
        # In production: self._ensure_model(); segments, _ = self.model.transcribe(audio_path)
        return ASRResult(
            text="[ASR transcription pending — faster-whisper model not loaded]",
            words=[],
        )

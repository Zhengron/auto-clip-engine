class LocalCVBackend:
    def detect_scenes(self, video_path: str) -> list:
        return []

    def assess_quality(self, video_path: str, start: float, end: float) -> float:
        return 0.8

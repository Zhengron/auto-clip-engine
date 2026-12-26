import os


def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


def list_files(directory: str, extensions: tuple = (".mp4", ".mov", ".avi")) -> list:
    if not os.path.exists(directory):
        return []
    return [
        os.path.join(directory, f)
        for f in os.listdir(directory)
        if f.lower().endswith(extensions)
    ]

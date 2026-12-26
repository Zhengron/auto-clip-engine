"""Task-scoped, transactional usage history, isolated from platform business data."""
import hashlib
import json
import sqlite3
from pathlib import Path


class UsageHistory:
    def __init__(self, directory: Path, materials: Path, records):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / 'incoming_usage.sqlite3'
        identity = [str(materials.resolve()), sorted(r['text'] for r in records)]
        self.scope = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute('CREATE TABLE IF NOT EXISTS usage (scope TEXT, kind TEXT, identity TEXT, uses INTEGER NOT NULL, PRIMARY KEY(scope, kind, identity))')
        return db

    def load(self):
        db = self.connect()
        try:
            rows = db.execute('SELECT kind,identity,uses FROM usage WHERE scope=?', (self.scope,)).fetchall()
            return {kind: {key: uses for k, key, uses in rows if k == kind} for kind in ('copy', 'material')}
        finally:
            db.close()

    def record(self, packages, results):
        identities = [('copy', p['information_fingerprint']) for p in packages]
        for result in results:
            manifest = json.loads(result.manifest.read_text(encoding='utf-8'))
            identities.extend(('material', s['source_path']) for s in manifest['storyboard'])
        db = self.connect()
        try:
            with db:
                db.executemany('INSERT INTO usage VALUES (?,?,?,1) ON CONFLICT(scope,kind,identity) DO UPDATE SET uses=uses+1',
                               [(self.scope, kind, key) for kind, key in identities])
        finally:
            db.close()

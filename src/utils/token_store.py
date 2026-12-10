import json
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict, Any

class TokenStore:
    def __init__(self, path: str = "temp/oauth_tokens.json"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write(self, data: Dict[str, Any]):
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def get(self, platform: str) -> Optional[Dict[str, Any]]:
        return self._read().get(platform)

    def set(self, platform: str, token: Dict[str, Any]):
        data = self._read()
        token = dict(token)
        token.setdefault("saved_at", datetime.utcnow().isoformat())
        data[platform] = token
        self._write(data)

    def delete(self, platform: str):
        data = self._read()
        if platform in data:
            del data[platform]
            self._write(data)

    def is_connected(self, platform: str) -> bool:
        tok = self.get(platform)
        if not tok:
            return False
        if tok.get("access_token"):
            return True
        return False

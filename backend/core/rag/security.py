"""Conservative filename-based filter for common credential files.

This does not detect secrets embedded in otherwise ordinary source files.
"""
from pathlib import PurePosixPath
import re

_SECRET_TOKEN = re.compile(r'\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,})\b')
_SECRET_ASSIGNMENT = re.compile(r'''(?i)((?:api[_-]?key|access[_-]?token|password|secret)\s*["']?\s*[:=]\s*["'])([^"'\n]+)(["'])''')

def redact_secrets(text: str) -> str:
    text = _SECRET_TOKEN.sub('[REDACTED]', text)
    return _SECRET_ASSIGNMENT.sub(r'\1[REDACTED]\3', text)

def sensitive_path(path: str) -> bool:
    parts = PurePosixPath(path.replace('\\', '/')).parts
    if not parts:
        return True
    lower = [part.lower() for part in parts]
    name = lower[-1]
    return (any(part in {'.ssh', '.aws', '.azure', '.gnupg'} for part in lower)
            or name == '.env' or name.startswith('.env.')
            or name in {'credentials.json', 'credentials.yaml', 'credentials.yml', 'secrets.json', 'secrets.yaml', 'secrets.yml', 'id_rsa', 'id_ed25519'}
            or name.endswith(('.pem', '.key', '.p12', '.pfx', '.sqlite', '.sqlite3', '.db')))

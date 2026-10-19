"""Print when POSTGREST_TOKEN expires (never prints the token itself)."""
import base64
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
token = os.environ["POSTGREST_TOKEN"].strip().strip('"')
segment = token.split(".")[1]
payload = json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))
fmt = "%Y-%m-%d %H:%M"
print("expires", time.strftime(fmt, time.localtime(payload["exp"])), "| now", time.strftime(fmt))

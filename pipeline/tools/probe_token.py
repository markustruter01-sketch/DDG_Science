"""Print only the issue and expiry dates inside the Earthdata token (a JWT's public middle part). Never the token."""
import base64
import json
import sys
from datetime import datetime, timezone
sys.path.insert(0, "pipeline")
from watchtower.radar.remote import token  # noqa: E402

mid = token().split(".")[1]
claims = json.loads(base64.urlsafe_b64decode(mid + "=" * (-len(mid) % 4)))
for k in ("iat", "exp"):
    if k in claims:
        print(k, datetime.fromtimestamp(claims[k], timezone.utc).isoformat())
print("now", datetime.now(timezone.utc).isoformat())
print("claim names", sorted(claims))

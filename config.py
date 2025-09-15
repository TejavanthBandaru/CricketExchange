# config.py
import os

# === EntitySport v2 host (use documented restapi host) ===
ENTITYSPORT_BASE = os.getenv("ENTITYSPORT_BASE", "https://restapi.entitysport.com/v2")

# === Credentials (env-only; fail fast if missing) ===
ENTITYSPORT_ACCESS_KEY = os.getenv("ENTITYSPORT_ACCESS_KEY", "4817892d9f3db15a8f150cca6cf002e3")
ENTITYSPORT_SECRET_KEY = os.getenv("ENTITYSPORT_SECRET_KEY", "37b777865db9c1547627a8b69afbc760")

# Validate credentials are provided
if not ENTITYSPORT_ACCESS_KEY or not ENTITYSPORT_SECRET_KEY:
    print("WARNING: ENTITYSPORT_ACCESS_KEY and ENTITYSPORT_SECRET_KEY should be set as environment variables")
    print("Example: export ENTITYSPORT_ACCESS_KEY=your_key_here")
    print("Example: export ENTITYSPORT_SECRET_KEY=your_secret_here")

# If you have a long-lived token from the panel, paste here (optional).
# If provided, auth() won’t run at startup; we’ll still refresh when 401/403.
ENTITYSPORT_STATIC_TOKEN = os.getenv("SPORTS_ENTITY_AUTH_TOKEN", "")

# Feature flags
INCLUDE_COMMENTARY = int(os.getenv("INCLUDE_COMMENTARY", "1"))  # default ON

# Networking
API_TIMEOUT = int(os.getenv("API_TIMEOUT", "25"))

# Token cache TTL (seconds). EntitySport usually gives long tokens; we refresh conservatively.
TOKEN_TTL = int(os.getenv("TOKEN_TTL", "3000"))  # ~50 minutes

# Pagination defaults
DEFAULT_PER_PAGE = int(os.getenv("DEFAULT_PER_PAGE", "50"))

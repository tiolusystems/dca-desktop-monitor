"""Version of a synthetic future release, never a production release."""
from backend.app_lifecycle import APP_VERSION

major, minor, patch = map(int, APP_VERSION.split("."))
FUTURE_VERSION = f"{major}.{minor}.{patch + 1}"

import sys

from src.cm.apps.chain import secrets

sys.modules[__name__] = secrets

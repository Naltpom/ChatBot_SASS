import sys

from src.cm.apps.chain.hooks import service

sys.modules[__name__] = service

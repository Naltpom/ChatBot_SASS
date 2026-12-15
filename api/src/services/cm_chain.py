import sys

from src.cm.apps.chain import service

sys.modules[__name__] = service

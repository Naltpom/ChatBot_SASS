import sys

from src.cm.apps.content.archive import service

sys.modules[__name__] = service

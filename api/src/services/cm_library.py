import sys

from src.cm.apps.content.library import service

sys.modules[__name__] = service

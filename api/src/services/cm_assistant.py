import sys

from src.cm.apps.espace.assistant import service

sys.modules[__name__] = service

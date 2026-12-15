import sys

from src.cm.apps.content.recipe import service

sys.modules[__name__] = service

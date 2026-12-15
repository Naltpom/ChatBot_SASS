import sys

from src.cm.apps.content.posts import service

sys.modules[__name__] = service

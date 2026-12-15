import sys

from src.cm.apps.community.inbox import service

sys.modules[__name__] = service

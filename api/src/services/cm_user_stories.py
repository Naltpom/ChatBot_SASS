import sys

from src.cm.apps.admin.user_stories import service

sys.modules[__name__] = service

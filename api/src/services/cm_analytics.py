import sys

from src.cm.apps.admin.analytics import service

sys.modules[__name__] = service

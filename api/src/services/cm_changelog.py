import sys

from src.cm.apps.admin.changelog import service

sys.modules[__name__] = service

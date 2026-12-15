import sys

from src.cm.apps.admin.storage import service

sys.modules[__name__] = service

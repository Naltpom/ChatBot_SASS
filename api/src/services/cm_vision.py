import sys

from src.cm.apps.admin.vision import service

sys.modules[__name__] = service

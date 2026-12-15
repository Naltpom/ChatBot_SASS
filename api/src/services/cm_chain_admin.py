import sys

from src.cm.apps.admin.chain import service

sys.modules[__name__] = service

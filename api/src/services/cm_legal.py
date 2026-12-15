import sys

from src.cm.apps.admin.legal import service

sys.modules[__name__] = service

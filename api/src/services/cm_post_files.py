import sys

from src.cm.apps.content.post_files import service

sys.modules[__name__] = service

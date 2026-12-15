import sys

from src.cm.apps.content.post_uploads import service

sys.modules[__name__] = service

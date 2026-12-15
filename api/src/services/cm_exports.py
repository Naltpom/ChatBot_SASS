import sys

from src.cm.apps.content.exports import service

sys.modules[__name__] = service

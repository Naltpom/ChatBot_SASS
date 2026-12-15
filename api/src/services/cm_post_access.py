import sys

from src.cm.apps.content.posts import access

sys.modules[__name__] = access

import sys

from src.cm.apps.content.posts import ready

sys.modules[__name__] = ready

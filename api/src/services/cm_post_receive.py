import sys

from src.cm.apps.content.posts import receive

sys.modules[__name__] = receive

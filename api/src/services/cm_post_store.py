import sys

from src.cm.apps.content.posts import store

sys.modules[__name__] = store

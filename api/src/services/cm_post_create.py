import sys

from src.cm.apps.content.posts import create

sys.modules[__name__] = create

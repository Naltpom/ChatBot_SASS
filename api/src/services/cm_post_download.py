import sys

from src.cm.apps.content.posts import download

sys.modules[__name__] = download

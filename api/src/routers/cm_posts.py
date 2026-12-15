import sys

from src.cm.apps.content.posts import router

sys.modules[__name__] = router

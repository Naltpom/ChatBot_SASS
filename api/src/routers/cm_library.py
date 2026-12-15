import sys

from src.cm.apps.content.library import router

sys.modules[__name__] = router

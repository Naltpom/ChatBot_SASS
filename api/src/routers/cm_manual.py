import sys

from src.cm.apps.content.manual import router

sys.modules[__name__] = router

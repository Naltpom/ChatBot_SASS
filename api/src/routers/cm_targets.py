import sys

from src.cm.apps.content.targets import router

sys.modules[__name__] = router

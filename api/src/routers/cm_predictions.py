import sys

from src.cm.apps.content.stats import router

sys.modules[__name__] = router

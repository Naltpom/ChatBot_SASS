import sys

from src.cm.apps.community.meta import router

sys.modules[__name__] = router

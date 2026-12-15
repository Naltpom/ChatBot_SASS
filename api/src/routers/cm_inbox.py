import sys

from src.cm.apps.community.inbox import router

sys.modules[__name__] = router

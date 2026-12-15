import sys

from src.cm.apps.admin.analytics import router

sys.modules[__name__] = router

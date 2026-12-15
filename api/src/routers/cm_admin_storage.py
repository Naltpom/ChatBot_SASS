import sys

from src.cm.apps.admin.storage import router

sys.modules[__name__] = router

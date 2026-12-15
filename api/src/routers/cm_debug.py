import sys

from src.cm.apps.admin.debug import router

sys.modules[__name__] = router

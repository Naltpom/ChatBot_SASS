import sys

from src.cm.apps.admin.admin_public import router

sys.modules[__name__] = router

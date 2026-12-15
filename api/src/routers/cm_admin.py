import sys

from src.cm.apps.admin.admin import router

sys.modules[__name__] = router

import sys

from src.cm.apps.admin.chain import router

sys.modules[__name__] = router

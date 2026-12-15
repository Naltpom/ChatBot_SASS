import sys

from src.cm.apps.admin.vision import router

sys.modules[__name__] = router

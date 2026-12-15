import sys

from src.cm.apps.chain import router

sys.modules[__name__] = router

import sys

from src.cm.apps.chain.hooks import router

sys.modules[__name__] = router

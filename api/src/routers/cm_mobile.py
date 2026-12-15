import sys

from src.cm.apps.espace.mobile import router

sys.modules[__name__] = router

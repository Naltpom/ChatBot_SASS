import sys

from src.cm.apps.espace.accounts import router

sys.modules[__name__] = router

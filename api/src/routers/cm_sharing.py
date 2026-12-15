import sys

from src.cm.apps.espace.sharing import router

sys.modules[__name__] = router

import sys

from src.cm.apps.espace.notifications import router

sys.modules[__name__] = router

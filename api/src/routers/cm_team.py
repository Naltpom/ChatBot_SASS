import sys

from src.cm.apps.espace.team import router

sys.modules[__name__] = router

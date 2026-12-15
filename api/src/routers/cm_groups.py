import sys

from src.cm.apps.espace.groups import router

sys.modules[__name__] = router

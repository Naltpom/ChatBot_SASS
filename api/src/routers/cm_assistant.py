import sys

from src.cm.apps.espace.assistant import router

sys.modules[__name__] = router

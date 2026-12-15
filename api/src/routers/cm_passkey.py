import sys

from src.cm.apps.espace.passkey import router

sys.modules[__name__] = router

import sys

from src.cm.apps.espace.biometric import router

sys.modules[__name__] = router

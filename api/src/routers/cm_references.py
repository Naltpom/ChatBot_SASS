import sys

from src.cm.apps.community.references import router

sys.modules[__name__] = router

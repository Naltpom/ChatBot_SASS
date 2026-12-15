import sys

from src.cm.apps.content.calendar import router

sys.modules[__name__] = router

import sys

from src.cm.apps.content.exports import router

sys.modules[__name__] = router

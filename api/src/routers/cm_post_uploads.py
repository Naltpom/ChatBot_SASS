import sys

from src.cm.apps.content.post_uploads import router

sys.modules[__name__] = router

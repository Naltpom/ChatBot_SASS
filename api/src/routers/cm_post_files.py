import sys

from src.cm.apps.content.post_files import router

sys.modules[__name__] = router

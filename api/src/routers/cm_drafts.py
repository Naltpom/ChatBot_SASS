import sys

from src.cm.apps.content.drafts import router

sys.modules[__name__] = router

import sys

from src.cm.apps.espace.invite_links import router

sys.modules[__name__] = router

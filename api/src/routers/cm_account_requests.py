import sys

from src.cm.apps.espace.account_requests import router

sys.modules[__name__] = router

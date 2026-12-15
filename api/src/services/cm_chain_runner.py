import sys

from src.cm.apps.chain import runner

sys.modules[__name__] = runner

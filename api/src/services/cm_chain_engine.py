import sys

from src.cm.apps.chain import engine

sys.modules[__name__] = engine

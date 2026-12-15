import sys

from src.cm.apps.admin.changelog import diffusion

sys.modules[__name__] = diffusion

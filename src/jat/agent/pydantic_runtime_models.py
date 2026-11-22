"""Compatibility module alias for :mod:`jat.agent.runtime.models`."""
import sys as _sys
from jat.agent.runtime import models as _implementation
_sys.modules[__name__] = _implementation

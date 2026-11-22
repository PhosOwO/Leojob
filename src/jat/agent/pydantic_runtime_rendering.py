"""Compatibility module alias for :mod:`jat.agent.runtime.rendering`."""
import sys as _sys
from jat.agent.runtime import rendering as _implementation
_sys.modules[__name__] = _implementation

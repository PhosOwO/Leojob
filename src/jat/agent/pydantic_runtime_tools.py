"""Compatibility module alias for :mod:`jat.agent.runtime.tools`."""
import sys as _sys
from jat.agent.runtime import tools as _implementation
_sys.modules[__name__] = _implementation

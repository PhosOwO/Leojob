"""Compatibility module alias for :mod:`jat.agent.runtime.stream`."""
import sys as _sys
from jat.agent.runtime import stream as _implementation
_sys.modules[__name__] = _implementation

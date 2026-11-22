"""Compatibility module alias for :mod:`jat.agent.runtime.privacy`."""
import sys as _sys
from jat.agent.runtime import privacy as _implementation
_sys.modules[__name__] = _implementation

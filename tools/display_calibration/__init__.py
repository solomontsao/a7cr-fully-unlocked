"""Independent A7CR display research, without device access or firmware deployment.

The native consumer replay runs original display functions in an emulator.  It
does not establish LCD routing or install a display feature in camera firmware.
"""

from .native import NativeParameters, NativeTransaction, compose_parameters

__all__ = ['NativeParameters', 'NativeTransaction', 'compose_parameters']

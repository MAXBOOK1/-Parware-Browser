"""Checks for the Windows x64 Python process required by the native DLL."""
import struct
import sys
import sysconfig


def supports_native_bridge():
    return (sys.platform == "win32" and sysconfig.get_platform().lower() == "win-amd64"
            and struct.calcsize("P") == 8)

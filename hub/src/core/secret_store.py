"""Windows-user encrypted local secret storage for AVDeck providers."""

from __future__ import annotations

import base64
import binascii
import ctypes
import os
import re
from ctypes import wintypes
from pathlib import Path

from ..utils.path_resolver import get_resolver


class SecretStoreError(RuntimeError):
    """Raised when a local provider secret cannot be protected."""


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


class SecretStore:
    """Store API keys with Windows DPAPI in AVDeck's ignored data directory."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = (
            Path(root).resolve()
            if root is not None
            else Path(get_resolver().get_path("data")) / "secrets"
        )

    def set(self, name: str, value: str) -> None:
        path = self._path(name)
        protected = self._protect(value.encode("utf-8"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64encode(protected))

    def get(self, name: str) -> str | None:
        path = self._path(name)
        if not path.is_file():
            return None
        try:
            protected = base64.b64decode(path.read_bytes(), validate=True)
            return self._unprotect(protected).decode("utf-8")
        except (binascii.Error, OSError, UnicodeDecodeError, ValueError) as exc:
            raise SecretStoreError(
                f"Could not read protected secret {name!r}"
            ) from exc

    def delete(self, name: str) -> None:
        self._path(name).unlink(missing_ok=True)

    def _path(self, name: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", name):
            raise SecretStoreError(f"Invalid secret name: {name!r}")
        return self.root / f"{name}.bin"

    @staticmethod
    def _protect(data: bytes) -> bytes:
        return SecretStore._crypt("CryptProtectData", data)

    @staticmethod
    def _unprotect(data: bytes) -> bytes:
        return SecretStore._crypt("CryptUnprotectData", data)

    @staticmethod
    def _crypt(function_name: str, data: bytes) -> bytes:
        if os.name != "nt":
            raise SecretStoreError(
                "Protected API-key storage is available only on Windows"
            )
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        source_buffer = (ctypes.c_byte * len(data)).from_buffer_copy(data)
        source = _DataBlob(len(data), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_byte)))
        output = _DataBlob()
        function = getattr(crypt32, function_name)
        function.argtypes = [
            ctypes.POINTER(_DataBlob),
            wintypes.LPCWSTR,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        function.restype = wintypes.BOOL
        if not function(
            ctypes.byref(source),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(output),
        ):
            raise SecretStoreError(f"{function_name} failed")
        try:
            return ctypes.string_at(output.pbData, output.cbData)
        finally:
            kernel32.LocalFree(output.pbData)

"""User-scoped password storage. Only opaque application-owned accounts reach these APIs."""

from __future__ import annotations

import ctypes as ct
import re
import subprocess
import sys

from .files import ProjectError
from .providers import MAX_KEY, validate_key

SERVICE = "llm-dev-cli"
UNAVAILABLE = (
    "OS 보안 저장소에 접근할 수 없습니다. 잠금과 접근 권한을 확인하세요. "
    "키를 저장하지 않고 직접 입력해 실행할 수도 있습니다."
)
MISSING = "저장된 키를 찾을 수 없습니다. 새 키를 입력하고 연결을 다시 저장하세요."


def _windows(action: str, account: str, value: bytes) -> bytes:
    if sys.platform != "win32":
        raise ProjectError(UNAVAILABLE)
    from ctypes import wintypes as wt

    class Credential(ct.Structure):
        _fields_ = [
            ("flags", wt.DWORD),
            ("kind", wt.DWORD),
            ("name", wt.LPWSTR),
            ("comment", wt.LPWSTR),
            ("written", wt.FILETIME),
            ("size", wt.DWORD),
            ("blob", ct.c_void_p),
            ("persist", wt.DWORD),
            ("count", wt.DWORD),
            ("attributes", ct.c_void_p),
            ("alias", wt.LPWSTR),
            ("user", wt.LPWSTR),
        ]

    api = ct.WinDLL("Advapi32.dll", use_last_error=True)
    ptr = ct.POINTER(Credential)
    target = f"{SERVICE}/{account}"
    generic = 1  # CRED_TYPE_GENERIC
    if action == "write":
        data = ct.create_string_buffer(value)
        entry = Credential(
            kind=generic,
            name=target,
            size=len(value),
            blob=ct.cast(data, ct.c_void_p),
            persist=2,  # CRED_PERSIST_LOCAL_MACHINE: this user, on this machine
            user=SERVICE,
        )
        api.CredWriteW.argtypes = [ptr, wt.DWORD]
        if not api.CredWriteW(ct.byref(entry), 0):
            raise ProjectError(UNAVAILABLE)
    elif action == "delete":
        api.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
        if not api.CredDeleteW(target, generic, 0) and ct.get_last_error() != 1168:
            raise ProjectError(UNAVAILABLE)
    else:
        found = ptr()
        api.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(ptr)]
        api.CredFree.argtypes = [ct.c_void_p]
        api.CredFree.restype = None
        if not api.CredReadW(target, generic, 0, ct.byref(found)):
            raise ProjectError(MISSING if ct.get_last_error() == 1168 else UNAVAILABLE)
        try:
            record = found.contents
            if not record.blob or not 0 < record.size <= MAX_KEY:
                raise ProjectError(MISSING)
            return ct.string_at(record.blob, record.size)
        finally:
            api.CredFree(found)
    return b""


def _mac(action: str, account: str, value: bytes) -> bytes:
    # SecItem keeps passwords out of subprocess arguments, environment and logs.
    cf = ct.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    sec = ct.CDLL("/System/Library/Frameworks/Security.framework/Security")
    ref = ct.c_void_p
    index = ct.c_long
    cf.CFDictionaryCreateMutable.argtypes = [ref, index, ref, ref]
    cf.CFDictionaryCreateMutable.restype = ref
    cf.CFDictionarySetValue.argtypes = [ref, ref, ref]
    cf.CFDictionarySetValue.restype = None
    cf.CFStringCreateWithCString.argtypes = [ref, ct.c_char_p, ct.c_uint32]
    cf.CFStringCreateWithCString.restype = ref
    cf.CFDataCreate.argtypes = [ref, ct.c_char_p, index]
    cf.CFDataCreate.restype = ref
    cf.CFDataGetLength.argtypes = [ref]
    cf.CFDataGetLength.restype = index
    cf.CFDataGetBytePtr.argtypes = [ref]
    cf.CFDataGetBytePtr.restype = ref
    cf.CFRelease.argtypes = [ref]
    cf.CFRelease.restype = None
    sec.SecItemAdd.argtypes = [ref, ref]
    sec.SecItemCopyMatching.argtypes = [ref, ct.POINTER(ref)]
    sec.SecItemDelete.argtypes = [ref]

    # NULL callbacks: hold owned values ourselves until the query finishes.
    owned = []

    def keep(obj):
        if not obj:
            raise ProjectError(UNAVAILABLE)
        owned.append(obj)
        return obj

    def put(key, obj):
        cf.CFDictionarySetValue(query, ref.in_dll(sec, key), obj)

    try:
        query = keep(cf.CFDictionaryCreateMutable(None, 0, None, None))
        put("kSecClass", ref.in_dll(sec, "kSecClassGenericPassword"))
        for attr, item in (("kSecAttrService", SERVICE), ("kSecAttrAccount", account)):
            put(attr, keep(cf.CFStringCreateWithCString(None, item.encode(), 0x08000100)))
        if action == "write":
            put("kSecValueData", keep(cf.CFDataCreate(None, value, len(value))))
            status = sec.SecItemAdd(query, None)
        elif action == "delete":
            status = sec.SecItemDelete(query)
            if status == -25300:  # errSecItemNotFound
                return b""
        else:
            put("kSecReturnData", ref.in_dll(cf, "kCFBooleanTrue"))
            result = ref()
            status = sec.SecItemCopyMatching(query, ct.byref(result))
            if status == -25300:
                raise ProjectError(MISSING)
            if not status:
                size = cf.CFDataGetLength(keep(result))
                if not 0 < size <= MAX_KEY:
                    raise ProjectError(MISSING)
                return ct.string_at(cf.CFDataGetBytePtr(result), size)
        if status:
            raise ProjectError(UNAVAILABLE)
        return b""
    finally:
        for obj in reversed(owned):
            cf.CFRelease(obj)


def _linux(action: str, account: str, value: bytes) -> bytes:
    args = {"write": ["store", f"--label={SERVICE}"], "read": ["lookup"], "delete": ["clear"]}
    result = subprocess.run(
        ["/usr/bin/secret-tool", *args[action], "application", SERVICE, "account", account],
        input=value,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=30,
    )
    if result.returncode:
        raise ProjectError(UNAVAILABLE)
    return result.stdout.rstrip(b"\r\n")


def _access(action: str, account: str, value: str = "") -> str:
    if not re.fullmatch("[0-9a-f]{64}", account):
        raise ProjectError(UNAVAILABLE)
    try:
        backend = {"win32": _windows, "darwin": _mac, "linux": _linux}.get(sys.platform)
        if backend is None:
            raise ProjectError(UNAVAILABLE)
        return backend(action, account, value.encode("ascii")).decode("ascii")
    except (AttributeError, OSError, ValueError, ct.ArgumentError, subprocess.SubprocessError):
        raise ProjectError(UNAVAILABLE) from None


def write(account: str, key: str) -> None:
    _access("write", account, validate_key(key))


def read(account: str) -> str:
    return validate_key(_access("read", account))


def delete(account: str) -> None:
    _access("delete", account)

"""Windows task-directory permissions, bound to the initiating user.

This module performs local filesystem/token work only. No USB imports, device
commands or request replay are involved in recovering an older jobs directory.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import re
import stat
import uuid

SYSTEM_SID = "S-1-5-18"
ADMINISTRATORS_SID = "S-1-5-32-544"
APP_FOLDER = "A7CR Firmware Studio"
REPAIR_FOLDER = "acl-repair"
_READ_CONTROL = 0x00020000
_WRITE_DAC = 0x00040000
_WRITE_OWNER = 0x00080000


def _libraries():
    if os.name != "nt":
        raise OSError("Windows 任务权限检查只能在 Windows 上执行。")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    pointer = ctypes.c_void_p
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = (pointer,)
    kernel.LocalFree.restype = pointer
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME))
    kernel.GetProcessTimes.restype = wintypes.BOOL
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    adv.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    adv.OpenProcessToken.restype = wintypes.BOOL
    adv.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, pointer, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    adv.GetTokenInformation.restype = wintypes.BOOL
    adv.ConvertSidToStringSidW.argtypes = (pointer, ctypes.POINTER(wintypes.LPWSTR))
    adv.ConvertSidToStringSidW.restype = wintypes.BOOL
    adv.GetSecurityInfo.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.DWORD,
        ctypes.POINTER(pointer), ctypes.POINTER(pointer), ctypes.POINTER(pointer), ctypes.POINTER(pointer), ctypes.POINTER(pointer))
    adv.GetSecurityInfo.restype = wintypes.DWORD
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.POINTER(pointer), ctypes.POINTER(wintypes.DWORD))
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    adv.GetSecurityDescriptorDacl.argtypes = (pointer, ctypes.POINTER(wintypes.BOOL), ctypes.POINTER(pointer), ctypes.POINTER(wintypes.BOOL))
    adv.GetSecurityDescriptorDacl.restype = wintypes.BOOL
    adv.GetSecurityDescriptorOwner.argtypes = (pointer, ctypes.POINTER(pointer), ctypes.POINTER(wintypes.BOOL))
    adv.GetSecurityDescriptorOwner.restype = wintypes.BOOL
    adv.SetSecurityInfo.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, pointer, pointer, pointer, pointer)
    adv.SetSecurityInfo.restype = wintypes.DWORD
    return kernel, adv


def _sid_text(sid, kernel, adv):
    text = wintypes.LPWSTR()
    if not adv.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return text.value
    finally:
        kernel.LocalFree(ctypes.cast(text, ctypes.c_void_p))


def _token_user(token, kernel, adv):
    size = wintypes.DWORD()
    adv.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser
    if not size.value:
        raise ctypes.WinError(ctypes.get_last_error())
    buffer = ctypes.create_string_buffer(size.value)
    if not adv.GetTokenInformation(token, 1, buffer, size, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
    return _sid_text(sid, kernel, adv)


def _created(process, kernel):
    values = [wintypes.FILETIME() for _ in range(4)]
    if not kernel.GetProcessTimes(process, *(ctypes.byref(value) for value in values)):
        raise ctypes.WinError(ctypes.get_last_error())
    return (values[0].dwHighDateTime << 32) | values[0].dwLowDateTime


def current_user_sid():
    """TokenUser is an individual user even when the token's default owner is BA."""
    kernel, adv = _libraries()
    token = wintypes.HANDLE()
    if not adv.OpenProcessToken(kernel.GetCurrentProcess(), 0x8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return _token_user(token, kernel, adv)
    finally:
        kernel.CloseHandle(token)


def current_process_binding():
    kernel, _ = _libraries()
    return {"pid": os.getpid(), "created": _created(kernel.GetCurrentProcess(), kernel)}


def local_appdata(token=None):
    """Use the actual per-user known folder, not the elevated process's env."""
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    ole = ctypes.WinDLL("ole32", use_last_error=True)
    shell.SHGetKnownFolderPath.argtypes = (ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(wintypes.LPWSTR))
    shell.SHGetKnownFolderPath.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    guid = ctypes.create_string_buffer(uuid.UUID("f1b32785-6fba-4fcf-9d55-7b8e7f157091").bytes_le)
    text = wintypes.LPWSTR()
    result = shell.SHGetKnownFolderPath(guid, 0, token, ctypes.byref(text))
    try:
        if result != 0 or not text.value:
            raise OSError("无法核实发起用户的 LocalAppData：HRESULT 0x%08x" % (result & 0xffffffff))
        path = Path(text.value)
        if not path.is_absolute():
            raise ValueError("Windows 返回的 LocalAppData 不是绝对路径。")
        return path
    finally:
        if text:
            ole.CoTaskMemFree(ctypes.cast(text, ctypes.c_void_p))


@contextmanager
def _debug_query_privilege(kernel, adv):
    """Temporarily query the initiating user's token after cross-account UAC."""
    class Luid(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]
    class Privileges(ctypes.Structure):
        _fields_ = [("count", wintypes.DWORD), ("luid", Luid), ("attributes", wintypes.DWORD)]
    adv.LookupPrivilegeValueW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(Luid))
    adv.LookupPrivilegeValueW.restype = wintypes.BOOL
    adv.AdjustTokenPrivileges.argtypes = (wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(Privileges),
        wintypes.DWORD, ctypes.POINTER(Privileges), ctypes.POINTER(wintypes.DWORD))
    adv.AdjustTokenPrivileges.restype = wintypes.BOOL
    token, new, previous = wintypes.HANDLE(), Privileges(), Privileges()
    size, changed = wintypes.DWORD(), False
    try:
        if not adv.OpenProcessToken(kernel.GetCurrentProcess(), 0x28, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not adv.LookupPrivilegeValueW(None, "SeDebugPrivilege", ctypes.byref(new.luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        new.count, new.attributes = 1, 2
        ctypes.set_last_error(0)
        if not adv.AdjustTokenPrivileges(token, False, ctypes.byref(new), ctypes.sizeof(previous), ctypes.byref(previous), ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        changed = True
        yield
    finally:
        if changed:
            adv.AdjustTokenPrivileges(token, False, ctypes.byref(previous), 0, None, None)
        if token:
            kernel.CloseHandle(token)


@contextmanager
def initiating_user(binding, expected_sid):
    """Resolve the live initiating process, refusing PID reuse and dead clients."""
    if (not isinstance(binding, dict) or set(binding) != {"pid", "created"}
            or type(binding["pid"]) is not int or not 0 < binding["pid"] <= 0xffffffff
            or type(binding["created"]) is not int or binding["created"] <= 0):
        raise ValueError("权限修复的发起进程身份不完整。")
    kernel, adv = _libraries()
    expected_sid = _user_sid(expected_sid)
    process, token = None, wintypes.HANDLE()
    def open_token():
        nonlocal process, token
        process = kernel.OpenProcess(0x1000, False, binding["pid"])
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            code = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(process, ctypes.byref(code)):
                raise ctypes.WinError(ctypes.get_last_error())
            if code.value != 259 or _created(process, kernel) != binding["created"]:
                raise ValueError("发起程序已退出或进程编号已被复用；未修复权限。")
            if not adv.OpenProcessToken(process, 0x8 | 0x4 | 0x2, ctypes.byref(token)):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            kernel.CloseHandle(process)
            process = None
            raise
    try:
        try:
            open_token()
        except PermissionError as error:
            if getattr(error, "winerror", None) != 5:
                raise
            # A different administrator may need SeDebugPrivilege to query the
            # original GUI's token. It is restored immediately after the query;
            # no process memory, code, filesystem or USB command is executed.
            with _debug_query_privilege(kernel, adv):
                open_token()
        sid = _token_user(token, kernel, adv)
        if sid != expected_sid:
            raise ValueError("权限修复请求所有者与发起进程用户不一致。")
        yield sid, local_appdata(token)
    finally:
        if token:
            kernel.CloseHandle(token)
        if process:
            kernel.CloseHandle(process)


class _FileInfo(ctypes.Structure):
    _fields_ = [("attributes", wintypes.DWORD), ("created", wintypes.FILETIME),
        ("accessed", wintypes.FILETIME), ("written", wintypes.FILETIME),
        ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD), ("size_low", wintypes.DWORD),
        ("links", wintypes.DWORD), ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD)]


def _info(handle, kernel):
    kernel.GetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.POINTER(_FileInfo))
    kernel.GetFileInformationByHandle.restype = wintypes.BOOL
    value = _FileInfo()
    if not kernel.GetFileInformationByHandle(handle, ctypes.byref(value)):
        raise ctypes.WinError(ctypes.get_last_error())
    if value.attributes & 0x400:
        raise ValueError("任务路径不能包含重解析点。")
    if not value.attributes & 0x10 and value.links != 1:
        raise ValueError("权限修复拒绝多硬链接文件。")
    return value


def expanded_path(path, kernel=None):
    """Expand existing 8.3 names without resolving a junction/symlink target.

    GetFinalPathNameByHandle returns long names; a valid input may contain the
    equivalent short spelling (for example the Windows TEMP/user directory).
    GetLongPathName only expands directory-entry names, so a different final
    target still fails the independent handle/path comparison below.
    """
    if kernel is None:
        kernel, _ = _libraries()
    kernel.GetLongPathNameW.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    kernel.GetLongPathNameW.restype = wintypes.DWORD
    value = ctypes.create_unicode_buffer(32768)
    length = kernel.GetLongPathNameW(os.path.abspath(path), value, len(value))
    if not length or length >= len(value):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(value.value.removeprefix("\\\\?\\"))


@contextmanager
def _file_handle(path, *, write=False, owner=False, read_data=False):
    """Open the object itself and keep it from being renamed while inspected."""
    kernel, adv = _libraries()
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.GetFinalPathNameByHandleW.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    kernel.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    # Microsoft documents MAXIMUM_ALLOWED as disabling SetSecurityInfo's
    # automatic propagation to existing children. We update every preflighted
    # object explicitly; sealing a parent must not traverse a junction or alter
    # an unrelated child's descriptor. No DELETE sharing keeps this exact
    # object stable, and file hashing uses this same handle rather than reopening.
    access = 0x02000000 if write or owner else _READ_CONTROL | 0x80 | (1 if read_data else 0)
    handle = kernel.CreateFileW(str(path), access, 3, None, 3, 0x02000000 | 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        _info(handle, kernel)
        name = ctypes.create_unicode_buffer(32768)
        length = kernel.GetFinalPathNameByHandleW(handle, name, len(name), 0)
        if not length or length >= len(name):
            raise ctypes.WinError(ctypes.get_last_error())
        actual = name.value.removeprefix("\\\\?\\")
        expected = expanded_path(path, kernel)
        if os.path.normcase(os.path.abspath(actual)) != os.path.normcase(os.path.abspath(expected)):
            raise ValueError("任务路径解析到其他位置；未更改权限。"
                + f" requested={str(path)!r}; expanded={str(expected)!r}; resolved={actual!r}")
        yield handle, kernel, adv
    finally:
        kernel.CloseHandle(handle)


def _owner(handle, kernel, adv):
    owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    status = adv.GetSecurityInfo(handle, 1, 1, ctypes.byref(owner), None, None, None, ctypes.byref(descriptor))
    if status:
        raise ctypes.WinError(status)
    try:
        return _sid_text(owner, kernel, adv)
    finally:
        kernel.LocalFree(descriptor)


def path_owner_sid(path):
    with _file_handle(path) as opened:
        return _owner(*opened)


def _user_sid(sid):
    if not isinstance(sid, str) or not re.fullmatch(r"S-1-(?:5-21|12-1)(?:-[0-9]+){4}", sid):
        raise ValueError("任务目录必须绑定实际用户 SID；不能使用 Administrators 等组身份。")
    return sid


def _set_private_acl(handle, kernel, adv, sid, *, set_owner=False):
    sid = _user_sid(sid)
    descriptor, owner, dacl = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    present, defaulted = wintypes.BOOL(), wintypes.BOOL()
    sddl = ("O:" + sid if set_owner else "") + "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;" + sid + ")"
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not adv.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)) or not present.value or not dacl:
            raise ValueError("私有目录 DACL 构造失败。")
        if set_owner and not adv.GetSecurityDescriptorOwner(descriptor, ctypes.byref(owner), ctypes.byref(defaulted)):
            raise ctypes.WinError(ctypes.get_last_error())
        status = adv.SetSecurityInfo(handle, 1, 0x80000004 | (1 if set_owner else 0), owner, None, dacl, None)
        if status:
            raise ctypes.WinError(status)
    finally:
        kernel.LocalFree(descriptor)


def seal_directory(path, *, creator=False):
    """Creation pins TokenUser; elevated resealing preserves that actual owner."""
    from platform_ops import assert_no_links
    path = assert_no_links(path)
    with _file_handle(path, write=True, owner=creator) as opened:
        handle, kernel, adv = opened
        if not _info(handle, kernel).attributes & 0x10:
            raise ValueError("任务权限只能封装目录。")
        sid = current_user_sid() if creator else _owner(*opened)
        # Old BA-owned directories need an explicit recovery, not a guess about
        # which account initiated a cross-account UAC prompt.
        _set_private_acl(*opened, sid, set_owner=creator)


def seal_created_request(path):
    """The new request's owner authenticates its user after a different-account UAC."""
    from platform_ops import assert_no_links
    path = assert_no_links(path)
    with _file_handle(path, write=True, owner=True) as opened:
        if _info(opened[0], opened[1]).attributes & 0x10:
            raise ValueError("任务请求必须是普通文件。")
        _set_private_acl(*opened, current_user_sid(), set_owner=True)


def _fingerprint(path, opened=None):
    if opened is None:
        with _file_handle(path, read_data=True) as opened:
            return _fingerprint(path, opened)
    handle, kernel, _ = opened
    before = _info(handle, kernel)
    if before.attributes & 0x10:
        raise ValueError("任务文件在核对期间变成目录。")
    kernel.SetFilePointerEx.argtypes = (wintypes.HANDLE, ctypes.c_longlong, ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD)
    kernel.SetFilePointerEx.restype = wintypes.BOOL
    kernel.ReadFile.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
    kernel.ReadFile.restype = wintypes.BOOL
    if not kernel.SetFilePointerEx(handle, 0, None, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    buffer, count = ctypes.create_string_buffer(1024 * 1024), wintypes.DWORD()
    digest, size = hashlib.sha256(), 0
    expected_size = (before.size_high << 32) | before.size_low
    while True:
        if not kernel.ReadFile(handle, buffer, len(buffer), ctypes.byref(count), None):
            raise ctypes.WinError(ctypes.get_last_error())
        if not count.value:
            break
        size += count.value
        if size > expected_size:
            raise ValueError("权限修复期间任务文件发生变化；请先结束活动任务。")
        digest.update(buffer.raw[:count.value])
    after = _info(handle, kernel)
    def identity(info):
        return (info.volume, info.index_high, info.index_low, info.size_high, info.size_low,
                info.written.dwHighDateTime, info.written.dwLowDateTime)
    if identity(before) != identity(after) or size != expected_size:
        raise ValueError("权限修复期间任务文件发生变化；请先结束活动任务。")
    return {"bytes": size, "sha256": digest.hexdigest()}


def repair_jobs_tree(root, sid):
    """Repair one validated jobs tree; do not touch file content or replay jobs.

    The caller must bind root and sid to the initiating process and request
    owner. All directory handles stay open without DELETE sharing throughout
    preflight/change/verification, so path ancestors cannot be renamed away.
    """
    from platform_ops import assert_no_links
    sid = _user_sid(sid)
    root = assert_no_links(root)
    if not root.is_dir():
        raise ValueError("旧任务目录不存在；无需执行权限修复。")
    files, directories, before = [], [], {}
    with ExitStack() as stack:
        def scan(directory):
            assert_no_links(directory)
            opened = stack.enter_context(_file_handle(directory, write=True))
            if not _info(opened[0], opened[1]).attributes & 0x10:
                raise ValueError("任务目录在检查期间发生变化。")
            directories.append((directory, opened))
            for path in sorted(directory.iterdir()):
                assert_no_links(path)
                if stat.S_ISDIR(path.lstat().st_mode):
                    scan(path)
                else:
                    files.append(path)
                    before[path.relative_to(root).as_posix()] = _fingerprint(path)
                if len(files) + len(directories) > 100000:
                    raise ValueError("任务记录过多，请先人工检查后再修复。")
        scan(root)  # Complete preflight before any permission mutation.
        for path in files:
            with _file_handle(path, write=True) as opened:
                name = path.relative_to(root).as_posix()
                if _fingerprint(path, opened) != before[name]:
                    raise ValueError("任务文件在修复前发生变化；已停止。")
                _set_private_acl(*opened, sid)
        for _, opened in reversed(directories):
            _set_private_acl(*opened, sid)
        after = {path.relative_to(root).as_posix(): _fingerprint(path) for path in files}
        if before != after:
            raise ValueError("权限修复后的任务文件核对失败。")
        return {"camera_io": False, "usb_device_enumeration": False, "device_commands_executed": 0,
                "automatic_retry": False, "replayed_jobs": 0, "hardware_acceptance": "pending",
                "directories_repaired": len(directories), "files_verified_unchanged": len(files),
                "files": after, "target": str(root)}

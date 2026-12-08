"""Host-only permissions and non-reentrant device-task ownership.

No camera imports or USB activity occur here. Windows uses a kernel mutex shared
across sessions; the per-job exclusive marker remains after errors/process exit.
"""
from __future__ import annotations
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import stat
import sys


def is_admin():
    if sys.platform == "win32":
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return hasattr(os, "geteuid") and os.geteuid() == 0


def is_reparse(path):
    try:
        st = Path(path).lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def assert_no_links(path):
    path = Path(path).absolute()
    if sys.platform == "win32" and str(path).startswith("\\\\"):
        raise ValueError("任务和固件须使用本机磁盘，不能使用网络路径。")
    if any(is_reparse(item) for item in (path, *path.parents)):
        raise ValueError("路径不能包含符号链接、目录联接或重解析点。")
    return path


def private_owner(path, directory=False):
    """Keep Windows' inherited per-user ACL; POSIX restores the invoking owner.

The elevated Windows helper seals the job root. Files inherit that ACL instead
of replacing it with the possibly different administrator's account alone.
"""
    if sys.platform == "win32":
        assert_no_links(path)
    elif is_reparse(path):
        raise ValueError("私有记录不能是符号链接。")
    os.chmod(path, 0o700 if directory else 0o600)
    if sys.platform != "win32" and is_admin() and os.environ.get("SUDO_UID", "").isdigit():
        import pwd
        uid = int(os.environ["SUDO_UID"])
        if uid > 0:
            os.chown(path, uid, pwd.getpwuid(uid).pw_gid, follow_symlinks=False)


@contextmanager
def windows_mutex(name=r"Global\A7CR-Firmware-Studio-Device"):
    """Fail closed if the global object cannot be opened or is already owned."""
    from ctypes import wintypes
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    api.CreateMutexW.restype = wintypes.HANDLE
    api.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    api.WaitForSingleObject.restype = wintypes.DWORD
    api.ReleaseMutex.argtypes = (wintypes.HANDLE,)
    api.ReleaseMutex.restype = wintypes.BOOL
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = api.CreateMutexW(None, False, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    owned = False
    try:
        wait = api.WaitForSingleObject(handle, 0)
        if wait == 0x80:
            owned = True
            raise ValueError("上一项设备任务异常结束；请先检查记录，不自动继续。")
        if wait == 0x102:
            raise ValueError("另一项相机维护任务正在运行，请等待其结束。")
        if wait != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        owned = True
        yield
    finally:
        if owned:
            api.ReleaseMutex(handle)
        api.CloseHandle(handle)


@contextmanager
def device_lock():
    if sys.platform == "win32":
        with windows_mutex():
            yield
        return
    if sys.platform != "darwin":
        raise PermissionError("设备操作只支持已适配的 macOS 或 Windows。")
    import fcntl
    fd = os.open("/private/var/tmp/a7cr-studio-device.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_nlink != 1:
            raise ValueError("设备锁文件不可信。")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("另一项相机维护任务正在运行，请等待其结束。") from None
        yield
    finally:
        os.close(fd)


def seal_directory_acl(path, *, creator=False):
    """Pin the creating user, then preserve that user when the helper elevates."""
    if sys.platform != "win32":
        return
    from windows_permissions import seal_directory
    seal_directory(path, creator=creator)

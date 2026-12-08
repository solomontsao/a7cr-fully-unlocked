"""Windows host contracts, USB-transition faults and native OS primitives.

These tests never enumerate a physical camera or install a driver. Native-only
checks are reported as skipped on macOS; they must run on the Windows build host.
"""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import os
import subprocess
import sys
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'engine'), str(ROOT / 'engine/transport'), str(ROOT / 'engine/transport/vendor')]
import common
import main as cli
import platform_ops as ops
import windows_host as wh
import windows_usb as wu
import read_backup as rb

NORMAL_PATH = 'PCIROOT(0)#PCI(1400)#USBROOT(0)#USB(3)'


def node(pid=0x0336, service='WinUSB', location=NORMAL_PATH):
    return dict(instance_id=rf'USB\VID_054C&PID_{pid:04X}\PRIVATE-SERIAL-1234',
                name='ILCE-7CR' if pid != 0x0336 else 'Sony service',
                service=service, status='OK', problem_code=0,
                location_paths=[location], hardware_ids=[rf'USB\VID_054C&PID_{pid:04X}'])


def test_pnp_identity_and_composite_physical_path():
    item = node(location=NORMAL_PATH+'#USBMI(00)')
    assert wh.pid_of(item) == 0x0336
    assert wh.physical_paths(item) == {NORMAL_PATH}
    assert wh.pid_of({'instance_id': r'USB\VID_1234&PID_0336\x'}) is None


def test_driver_status_redacts_body_instance_suffix(monkeypatch):
    monkeypatch.setattr(wh, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(wh, 'pnp_devices', lambda: [node()])
    result = wh.driver_status()
    assert result['ok'] and result['details']['camera_io'] is False
    assert 'PRIVATE-SERIAL' not in json.dumps(result)
    assert result['details']['devices'][0]['usb'] == '054c:0336'


def reported_normal_usb(monkeypatch, *, product='ILCE-7CR', serial='OFFLINE-REPORT-1234', interface_class=8):
    """Offline descriptors for the report's single-interface 054C:0E86 device."""
    interface = SimpleNamespace(bInterfaceClass=interface_class, bInterfaceSubClass=6, bInterfaceProtocol=0x50)
    device = SimpleNamespace(idProduct=0x0e86, iProduct=1, iSerialNumber=2 if serial else 0,
                             get_active_configuration=lambda: {(0, 0): interface})
    strings = {1: product, 2: serial}
    released = []
    usb = SimpleNamespace(core=SimpleNamespace(find=lambda **kwargs: [device]),
                          util=SimpleNamespace(get_string=lambda device, index: strings[index],
                                               dispose_resources=released.append))
    monkeypatch.setattr(rb, 'usb_modules', lambda: (usb, object()))
    # The report has one USBSTOR device, without an MI_xx composite interface.
    # Identification happens after its manual WinUSB installation.
    monkeypatch.setattr(wh, 'pnp_devices', lambda: [node(0x0e86)])
    return device, released


def test_reported_0e86_single_interface_a7cr_identifies_without_service_commands(monkeypatch):
    device, released = reported_normal_usb(monkeypatch)
    result = wh.identify()
    details = result['details']
    assert result['ok'] and details['camera_present'] and details['camera_count'] == 1
    assert details['identity'] == {
        'model': 'ILCE-7CR', 'normal_usb': '054c:0e86', 'normal_pid': 0x0e86,
        'usb_serial_sha256': hashlib.sha256(b'OFFLINE-REPORT-1234').hexdigest(),
        'method': 'USB_descriptors_and_MSC_interface', 'msc': True, 'version': '待服务读取',
    }
    assert details['descriptor_only'] and details['device_command_io'] is False
    assert details['service_present'] is False and details['descriptor_error'] is None
    assert details['devices'][0]['usb'] == '054c:0e86'
    assert 'MI_' not in details['devices'][0]['instance_id']
    assert 'OFFLINE-REPORT-1234' not in json.dumps(result)
    assert released == [device]


@pytest.mark.parametrize('change', [
    {'product': 'ILCE-7CM2'}, {'serial': None}, {'serial': '00000000'},
    {'serial': ' OFFLINE-REPORT-1234 '}, {'interface_class': 6},
])
def test_reported_0e86_and_pnp_name_cannot_prove_a7cr_identity(monkeypatch, change):
    device, released = reported_normal_usb(monkeypatch, **change)
    result = wh.identify()
    details = result['details']
    assert result['ok']  # The inventory succeeded; this is not a confirmed body.
    assert details['devices'][0]['name'] == 'ILCE-7CR'
    assert details['devices'][0]['usb'] == '054c:0e86'
    assert details['camera_present'] is False and details['camera_count'] == 0
    assert details['identity'] is None and details['descriptor_error']
    assert details['device_command_io'] is False
    assert released == [device]


def test_missing_normal_winusb_fails_before_claim(monkeypatch):
    monkeypatch.setattr(wu, 'pnp_devices', lambda: [node(0x0e86, 'USBSTOR')])
    usb = SimpleNamespace(util=SimpleNamespace(claim_interface=lambda *a: pytest.fail('must not claim')))
    with pytest.raises(ValueError, match='WinUSB'):
        wu.capture(usb, SimpleNamespace(), {'normal_pid': 0x0e86}, lambda *a, **kw: None)


def test_capture_requires_physical_port_and_no_old_service(monkeypatch):
    monkeypatch.setattr(wu, 'pnp_devices', lambda: [node(0x0e86)])
    usb = SimpleNamespace(util=SimpleNamespace(claim_interface=lambda *a: pytest.fail('must not claim')))
    interface = SimpleNamespace(bInterfaceClass=8, bInterfaceSubClass=6, bInterfaceProtocol=0x50)
    device = SimpleNamespace(bus=None, port_numbers=[], get_active_configuration=lambda: {(0, 0):interface})
    with pytest.raises(ValueError, match='端口'):
        wu.capture(usb, device, {'normal_pid': 0x0e86}, lambda *a, **kw: None)
    monkeypatch.setattr(wu, 'pnp_devices', lambda: [node(0x0e86), node()])
    with pytest.raises(ValueError, match='已存在'):
        wu.capture(usb, SimpleNamespace(), {'normal_pid': 0x0e86}, lambda *a, **kw: None)



def test_capture_refuses_non_bbb_msc_protocol(monkeypatch):
    monkeypatch.setattr(wu, 'pnp_devices', lambda: [node(0x0e86)])
    interface = SimpleNamespace(bInterfaceClass=8, bInterfaceSubClass=6, bInterfaceProtocol=1)
    device = SimpleNamespace(bus=1, port_numbers=[3], get_active_configuration=lambda: {(0,0):interface})
    usb = SimpleNamespace(util=SimpleNamespace(claim_interface=lambda *a: pytest.fail('must not claim')))
    with pytest.raises(ValueError, match='接口描述'):
        wu.capture(usb, device, {'normal_pid':0x0e86}, lambda *a, **kw: None)

def test_service_observation_never_opens_or_authenticates():
    seen = iter([[], [node()]])
    result = wu.observe_service([NORMAL_PATH], inventory=lambda: next(seen), pause=lambda _: None)
    assert result['instance_id'] == node()['instance_id']


@pytest.mark.parametrize('rows', [[node(location=NORMAL_PATH+'#USB(4)')], [node(), node()]])
def test_wrong_or_ambiguous_service_stops(rows):
    with pytest.raises(ValueError, match='位置'):
        wu.observe_service([NORMAL_PATH], inventory=lambda: rows)


def test_service_observation_timeout_without_retry():
    ticks = iter([0, 1, 31])
    calls = []
    with pytest.raises(TimeoutError):
        wu.observe_service([NORMAL_PATH], inventory=lambda: calls.append(True) or [], clock=lambda: next(ticks), pause=lambda _: None)
    assert len(calls) == 2


def test_service_driver_missing_or_wrong_port_never_claimed(monkeypatch):
    usb = SimpleNamespace(util=SimpleNamespace(claim_interface=lambda *a: pytest.fail('must not claim')))
    for rows in ([node(service='')], [node(location=NORMAL_PATH+'#USB(4)')], [node(), node()]):
        monkeypatch.setattr(wu, 'pnp_devices', lambda: rows)
        with pytest.raises(ValueError):
            wu.claim_service(usb, object(), node(0x0e86))
        with pytest.raises(ValueError):
            wu.check_service_driver(node(0x0e86))


def test_prepare_driver_authenticates_once_and_leaves_service_unopened(tmp_path, monkeypatch):
    serial = 'PRIVATE-SERIAL-1234'
    serial_sha = hashlib.sha256(serial.encode()).hexdigest()
    identity = dict(model='ILCE-7CR', normal_pid=0x0e86, usb_serial_sha256=serial_sha)
    normal = SimpleNamespace(iSerialNumber=1)
    calls = []
    usb = SimpleNamespace(core=SimpleNamespace(find=lambda **kw: normal), util=SimpleNamespace(
        get_string=lambda *a: serial, dispose_resources=lambda dev: calls.append('dispose')))
    monkeypatch.setattr(rb, 'normal_identity', lambda: identity)
    monkeypatch.setattr(rb, 'usb_modules', lambda: (usb, object()))
    monkeypatch.setattr(wu, 'capture', lambda *a: ((1, (3,)), node(0x0e86)))
    monkeypatch.setattr(wu, 'observe_service', lambda *a: node(service=''))
    import pmca.usb.driver.generic as generic
    import pmca.usb.sony as sony
    monkeypatch.setattr(generic, 'GenericUsbDriver', lambda backend: backend)
    class Auth:
        def __init__(self, backend):
            calls.append('auth-object')
        def start(self):
            calls.append('start')
        def authenticate(self):
            calls.append('authenticate')
    monkeypatch.setattr(sony, 'SonySenserAuthDevice', Auth)
    result = wu.prepare_service_driver(tmp_path, serial_sha)
    assert calls == ['auth-object', 'start', 'authenticate', 'dispose']
    assert result['details']['normal_authentication_count'] == 1
    assert result['details']['device_flash'] == 'not_performed'
    assert result['details']['service_authentication'] is False
    assert result['details']['worker_uploaded'] is False
    assert result['details']['manual_power_cycle_required'] is True
    saved = json.loads((tmp_path/'driver-preparation.json').read_text(encoding="utf-8"))
    assert saved['result']['ok'] is True
    assert 'PRIVATE-SERIAL' not in json.dumps(saved)


def test_prepare_driver_wrong_body_never_authenticates(tmp_path, monkeypatch):
    monkeypatch.setattr(rb, 'normal_identity', lambda: {'usb_serial_sha256':'a'*64})
    monkeypatch.setattr(rb, 'usb_modules', lambda: pytest.fail('must not open USB'))
    with pytest.raises(ValueError, match='身份'):
        wu.prepare_service_driver(tmp_path, 'b'*64)
    evidence = json.loads((tmp_path/'driver-preparation.json').read_text(encoding="utf-8"))
    assert evidence['result']['details']['normal_authentication_count'] == 0
    assert evidence['result']['details']['device_flash'] == 'not_performed'


def test_task_requires_admin_before_record(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, 'is_admin', lambda: False)
    with pytest.raises(PermissionError):
        with cli.device_job(tmp_path):
            pytest.fail('not authorized')
    assert not (tmp_path/'device-attempt.json').exists()


def test_task_marker_persists_after_exception_and_prevents_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, 'is_admin', lambda: True)
    monkeypatch.setattr(ops, 'device_lock', nullcontext)
    if sys.platform != 'win32':
        monkeypatch.setenv('SUDO_UID', str(os.getuid()))
    path = tmp_path.resolve()
    ops.seal_directory_acl(path, creator=True)
    with pytest.raises(RuntimeError, match='device error'):
        with cli.device_job(path):
            raise RuntimeError('device error')
    assert json.loads((path/'device-attempt.json').read_text(encoding="utf-8"))['replay_allowed'] is False
    with pytest.raises(FileExistsError):
        with cli.device_job(path):
            pytest.fail('must not replay')


def test_windows_private_json_does_not_use_posix_geteuid(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(ops, 'assert_no_links', lambda p: p)
    monkeypatch.setattr(ops, 'is_admin', lambda: pytest.fail('POSIX ownership must not be queried'))
    common.save_json(tmp_path/'中文-😀.json', {'message':'中文 😀'})
    assert json.loads((tmp_path/'中文-😀.json').read_text(encoding="utf-8")) == {'message':'中文 😀'}


def test_reparse_attribute_without_symlink_is_rejected(tmp_path, monkeypatch):
    real = Path.lstat
    def fake(path, **kwargs):
        if path == tmp_path:
            return SimpleNamespace(st_mode=0o40700, st_file_attributes=0x400)
        return real(path, **kwargs)
    monkeypatch.setattr(Path, 'lstat', fake)
    with pytest.raises(ValueError, match='重解析'):
        ops.assert_no_links(tmp_path/'child')


@pytest.mark.skipif(sys.platform != 'win32', reason='Native Windows kernel mutex requires Windows')
def test_native_global_mutex_blocks_other_process():
    name = 'Global\\A7CR-Test-' + uuid.uuid4().hex
    script = 'import sys; sys.path.insert(0, sys.argv[1]); import platform_ops\ntry:\n with platform_ops.windows_mutex(sys.argv[2]): pass\nexcept ValueError:\n sys.exit(42)\n'
    with ops.windows_mutex(name):
        child = subprocess.run([sys.executable, '-c', script, str(ROOT/'engine'), name], timeout=20)
        assert child.returncode == 42
    with ops.windows_mutex(name):
        pass


@pytest.mark.skipif(sys.platform != 'win32', reason='Native Windows DACL check requires Windows')
def test_native_private_directory_acl(tmp_path):
    ops.seal_directory_acl(tmp_path, creator=True)
    quoted = str(tmp_path).replace("'", "''")
    result = wh.powershell_json("$a=Get-Acl -LiteralPath '"+quoted+"'; [PSCustomObject]@{protected=$a.AreAccessRulesProtected; inherited=@($a.Access | Where-Object {$_.IsInherited}).Count; sids=@($a.Access | ForEach-Object {$_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value})} | ConvertTo-Json -Compress")
    assert result['protected'] is True and result['inherited'] == 0
    assert 'S-1-5-18' in result['sids'] and 'S-1-5-32-544' in result['sids']
    assert 'S-1-1-0' not in result['sids'] and 'S-1-5-32-545' not in result['sids']
    import windows_permissions
    assert windows_permissions.current_user_sid() in result['sids']
    assert windows_permissions.path_owner_sid(tmp_path) == windows_permissions.current_user_sid()
    ops.seal_directory_acl(tmp_path)
    assert windows_permissions.path_owner_sid(tmp_path) == windows_permissions.current_user_sid()
    common.save_json(tmp_path/'child.json', {'ok':True})


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows drive-letter semantics require Windows')
def test_windows_card_root_case_and_system_disk_refusal(monkeypatch):
    import card
    monkeypatch.setattr(Path, 'is_dir', lambda self: True)
    info = dict(MountPoint='E:\\', Internal=False, Writable=True, FilesystemType='exfat',
        RemovableMedia=True, BusProtocol='USB', DeviceIdentifier='partition-1', ParentWholeDisk='disk-1')
    assert card.validate_volume(Path('e:\\'), info)['DeviceIdentifier'] == 'partition-1'
    for change in ({'Internal':True}, {'DeviceTreePath':r'USB\VID_054C&PID_0E86'}, {'ParentWholeDisk':None}, {'Writable':False}):
        with pytest.raises(ValueError):
            card.validate_volume(Path('E:\\'), info | change)


@pytest.mark.skipif(sys.platform != 'win32', reason='Native Windows junction attributes require Windows')
def test_native_junction_in_job_path_is_rejected(tmp_path):
    target = tmp_path/'real'
    target.mkdir()
    link = tmp_path/'junction'
    qlink = str(link).replace("'", "''")
    qtarget = str(target).replace("'", "''")
    wh.powershell_json("New-Item -ItemType Junction -Path '"+qlink+"' -Target '"+qtarget+"' | Out-Null; @{created=$true} | ConvertTo-Json -Compress")
    try:
        assert ops.is_reparse(link)
        with pytest.raises(ValueError, match='重解析'):
            ops.assert_no_links(link/'child')
        assert target.is_dir()
    finally:
        link.rmdir()


@pytest.mark.parametrize("variable", ["PSModulePath", "PSMODULEPATH", "psmodulepath"])
def test_powershell_child_does_not_inherit_core_module_paths(monkeypatch, variable):
    """A pwsh→Python→powershell.exe launch needs its own Desktop search path."""
    monkeypatch.setattr(wh, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setenv(variable, r'C:\Program Files\PowerShell\7\Modules')
    parent = dict(os.environ)
    observed = {}
    def run(command, **kwargs):
        observed.update(kwargs)
        assert not any(key.casefold() == 'psmodulepath' for key in kwargs['env'])
        assert all(kwargs['env'].get(key) == value for key, value in parent.items()
                   if key.casefold() != 'psmodulepath')
        return SimpleNamespace(returncode=0, stdout=b'{"ok":true}', stderr=b'')
    monkeypatch.setattr(wh.subprocess, 'run', run)
    assert wh.powershell_json('@{ok=$true} | ConvertTo-Json') == {'ok':True}
    assert dict(os.environ) == parent


@pytest.mark.skipif(sys.platform != 'win32', reason='Real Windows PowerShell module loading requires Windows')
def test_native_powershell_ignores_incompatible_inherited_modules(tmp_path, monkeypatch):
    """Get-Acl must load the real Desktop module, not an inherited Core module."""
    modules = tmp_path/'CoreModules'
    module = modules/'Microsoft.PowerShell.Security'
    module.mkdir(parents=True)
    (module/'Microsoft.PowerShell.Security.psd1').write_text(
        "@{ModuleVersion='99.0.0'; RootModule='Microsoft.PowerShell.Security.psm1'; "
        "PowerShellVersion='7.0'; FunctionsToExport=@('Get-Acl')}\n", encoding='utf-8')
    (module/'Microsoft.PowerShell.Security.psm1').write_text(
        "function Get-Acl { throw 'Incompatible inherited module loaded' }; Export-ModuleMember -Function Get-Acl\n",
        encoding='utf-8')
    original = os.environ.get('PSModulePath', '')
    monkeypatch.setenv('PSModulePath', str(modules)+';'+original)
    quoted = str(tmp_path).replace("'", "''")
    result = wh.powershell_json(
        "$a=Get-Acl -LiteralPath '"+quoted+"'; "
        "[PSCustomObject]@{ok=($null -ne $a); module=(Get-Module Microsoft.PowerShell.Security).ModuleBase; "
        "edition=$PSEdition} | ConvertTo-Json -Compress")
    assert result['ok'] is True and result['edition'] == 'Desktop'
    assert str(modules).casefold() not in result['module'].casefold()
    assert os.environ['PSModulePath'].startswith(str(modules)+';')

"""Cold-start experiment. All connections across services are explicit.

The real AP user-space path reaches a thread-entry boundary. A host callback
then invokes the experimental worker, on virtual storage. Each CPU and the
post-load identities live only for the duration of this test.
"""
from copy import deepcopy

from sd260_boot_support import baseline
from sd260_firstframe_colour_joint import components
from sd260_firstframe_launch import run_launch
from sd260_firstframe_osal import ColourApp, inputs as app_inputs
from sd260_firstframe_stream import SingleDrive, sample
from sd260_firstframe_post import build
from sd260_guard_support import KEY
from sd260_handoff import SUCCESS, DECLINED
from sd260_session import sha
from test_sd260_integrated import inputs
from test_sd_native_transaction import CP, durable


def workspace(folder, *, progress=False):
    folder.mkdir(exist_ok=True, parents=True)
    session, _ = components(folder / 'support')
    pair = inputs.__wrapped__()
    files = baseline.__wrapped__(session, pair, lambda *_: None)
    return session, files, pair, build(folder / 'one-drive', progress=progress)


def worker(parts, case, *, volume='A'):
    session, files, (active, neutral), built = parts
    start, target, present, media = {
        'activate': (neutral, active, True, True),
        'neutralize': (active, neutral, True, True),
        'retain': (active, active, True, True),
        'empty': (active, None, True, True),
        'no-drive': (active, None, False, False),
    }[case]
    fs = deepcopy(files)
    fs[CP].data = session.expected(start)
    before = durable(fs)
    expected = before | {CP: session.expected(target or start)}
    m = SingleDrive(built, fs, target, expected, drive=volume,
                    media=sample(KEY, volume) if media else None, sd_present=present)
    from tools.sd_lut.runtime.firstframe_stream import NO_ROUTE, OPEN_FAILED
    status = 0 if target else (OPEN_FAILED if media else NO_ROUTE)
    m.boot(status)
    result, offer = m.publish_result()
    m.no_log()
    assert m.usr_ro and not m.fds and not m.sd_handles
    assert durable(m.files) == expected
    actual = bytes(m.files[CP].data)
    session.verify(actual, target or start)
    if target:
        assert result == SUCCESS and len(offer) == 2688
        assert m.frozen.files == expected and m.frozen.raw == target
        assert m.frozen.manifest(m.identity) == offer[8:-4]
    else:
        assert result == DECLINED and offer is None
    counts = [sum(e['op'] == 'sd_' + op for e in m.events) for op in ('open', 'read', 'close')]
    report = dict(case=case, worker_sha256=m.code['sha256'], cp_start=sha(before[CP]),
                  cp_frozen=sha(actual), offer_sha256=sha(offer) if offer else None,
                  raw_sha256=sha(target) if target else None, sdk=counts, sdk_status=status,
                  changed_files=sum(before[p] != expected[p] for p in before),
                  sdk_drive=volume if media else None, media_is_fixture=True,
                  verified_on_disk_in_memory=True, device_storage=False)
    return m, offer, report


def launch(parts, case, *, volume='A', n15=None):
    """A thread about to enter uxengine_init2 is not proof it called our worker."""
    def boundary(event):
        assert event['request'] == 131 and event['application_init_returned']
        assert event['application_thread_entered'] and event['thread_created']
        assert event['last_native_call'] == 'uxengine_init2'
        assert event['icdt_request'] == 5 and event['icdt_init_result'] == 0
        assert event['icdt_last_native_call'] == 'osal_rcv_msg_tmo'
        assert not event['natural_worker'] and not event['platform_ipc']
        return worker(parts, case, volume=volume)
    (m, offer, report), boot = run_launch(boundary, n15=n15)
    report['application'] = boot['application']
    report['host_callback'] = True
    return m, offer, report


def sender(machine):
    lib, sources = app_inputs()
    app = ColourApp(lib, cpu=machine.uc)
    app.load_app(sources['253'].read_bytes())
    return app


class Exchange:
    """Run the AP and CP programs with a single host-owned transfer each way.

    No CP code authorizes the loading of itself. The host independently reads
    back the loaded image before task startup. Only the colour offer is gated
    by the later READY, for this boot, ticket, request and slot. The test owner
    has to keep storage frozen across the entire measured interval.
    """
    def __init__(self, machine, cpu, *, slot, serial=0x1324, ticket=17):
        from sd260_continuity_control import approved
        from sd260_firstframe_post import Receiver, Publisher, key_of
        from sd260_handoff import Frozen
        from tools.native_recipe.cp_pack import CP_BASE

        self.machine, self.slot, self.serial = machine, slot, serial
        self.key = key_of(machine.identity, slot, serial, ticket)
        self.offer = approved(machine)
        assert self.offer and self.offer == machine.publish_result()[1]
        loaded = bytes(cpu.mem_read(CP_BASE, len(machine.frozen.files[CP])))
        assert loaded == machine.frozen.files[CP]
        witness = Frozen(machine.frozen.raw, durable(machine.files) | {CP: loaded},
                         machine.frozen.paths)
        self.measured = witness.manifest(machine.identity)
        self.api = sender(machine)
        self.tx = Publisher(self.api, machine.symbols['ff_poll'], self.key)
        self.rx = Receiver(cpu, self.key)
        self.selected = None
        self.receipt = None
        self.record = dict(loaded_before_any_handshake=True,
                           manifest_sha256=sha(self.measured), loaded_sha256=sha(loaded),
                           ticket=ticket, slot=slot+1, serial=serial, service_port='host-only',
                           osal_kernel_simulated=True, physical_completion=False, camera_io=False)

    def current(self):
        from sd260_handoff import Frozen
        machine = self.machine
        return Frozen.freeze(machine, machine.bin, durable(machine.files)).manifest(machine.identity)

    def offer_after_start(self, steps):
        from sd260_firstframe_post import READY, OFFER, SENT, CHOSEN
        assert steps == 6 and self.current() == self.measured
        status, ready = self.rx.step(READY, 1, value=2688, observed=steps)
        assert status == READY and len(ready) == 40
        assert self.tx.poll(ready, 2, offer=self.offer) == SENT
        assert self.api.sent == [self.offer] and not self.api.owned
        status, reply = self.rx.step(OFFER, 3, loaded=self.measured, body=self.api.sent[0])
        assert status == CHOSEN and reply is None
        assert self.current() == self.measured
        self.selected = self.api.colour(0, 10+self.slot, self.serial)
        assert len(self.selected) == 12 and self.selected[8] == 249 + self.slot
        self.record.update(start_steps=steps, ready_bytes=len(ready),
                           offer_sha256=sha(self.offer), offer_bytes=len(self.offer),
                           selector_bytes=len(self.selected), selector_sha256=sha(self.selected))
        return self.selected

    def accepted(self, packet, selector, native_return):
        from sd260_firstframe_post import SELECTED
        assert packet == self.selected and self.current() == self.measured
        result, none = self.rx.step(SELECTED, 4, body=packet,
                                    value=native_return, observed=selector)
        assert result == SELECTED and none is None
        self.record['confirmed_selector'] = selector

    def returned(self, published, consumed):
        from sd260_firstframe_post import SOFTWARE
        status, note = self.rx.step(SOFTWARE, 5, loaded=self.current(), value=published,
                                    observed=consumed)
        assert status == SOFTWARE and note and published == consumed > 0
        self.receipt = note
        self.record.update(note_sha256=sha(note), note_bytes=len(note),
                           published=published, consumed=consumed)
        assert self.tx.poll(note, 6, expected=consumed) == SOFTWARE
        assert not self.api.owned and not self.api.inbound

    def close(self):
        from sd260_firstframe_post import listener
        self.record.update(ap_steps=list(self.tx.steps), cp_steps=list(self.rx.steps),
                           kernel_events=[[e[0], *e[2:]] for e in self.api.events],
                           mailbox_transfers=[len(d) for d in self.api.sent],
                           processor=listener().report(), software_return=self.receipt is not None,
                           platform_ipc=False, hardware_completion=False, installable=False)
        self.api.close()
        return self.record

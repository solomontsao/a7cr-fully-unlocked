"""Independent representative replay for slot six, with a passive observer."""
import argparse
from pathlib import Path
import hashlib
import importlib.util
import json

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run(cp, bundle, p, output):
    def exercise(field):
        return p.profile_case(cp, bundle, 5, field, 2, 0)

    absolute = bundle.images['commit'].entries['nc_absolute_acquire']
    case = exercise(0)
    observed = {}

    class ReadOnly(p.ParentMachine):
        def _code(self, u, address, size, unused):
            a = self.a
            def r(i):
                return u.reg_read(getattr(a, 'UC_ARM_REG_R'+str(i)))
            def field(offset):
                return self.read32(p.COMMIT_STATE+offset)
            if address == 0x37982C:
                assert r(6) == p.MASTER+0xE18
                observed.setdefault('parent', []).append([self.read32(r(6)+i) for i in (0x3C, 0xA8, 0xB4)])
            if address in (absolute, 0xAD6662, 0x750584, 0x24E1A2) and field(4):
                epoch = field(4)
                record = observed.setdefault(epoch, dict(source=[], gamma=[], matrix=[], absolute=[]))
                if address == 0x24E1A2:
                    assert r(0) == p.SNAPSHOT+0xE18
                    record['source'].append([r(1), self.read32(r(0)+0xA8), self.read32(r(0)+0xB4)])
                elif address == 0x750584:
                    record['matrix'].append(r(3))
                elif address == 0xAD6662:
                    assert r(0) == 0x206E374
                    self.gamma_pending = (u.reg_read(a.UC_ARM_REG_LR) & ~1, record,
                                          [u.mem_read(r(0)+i, 1)[0] for i in (4,44)])
                elif address == absolute:
                    self.colour_pending = (u.reg_read(a.UC_ARM_REG_LR) & ~1, record,
                                           [r(1), r(2), field(20)])
            if getattr(self, 'gamma_pending', None) and self.gamma_pending[0] == address:
                _, record, args = self.gamma_pending
                record['gamma'].append(args+[r(0)])
                self.gamma_pending = None
            if getattr(self, 'colour_pending', None) and self.colour_pending[0] == address:
                _, record, args = self.colour_pending
                record['absolute'].append(args+[field(20)])
                self.colour_pending = None
            return super()._code(u, address, size, unused)

    original = p.ParentMachine
    p.ParentMachine = ReadOnly
    try:
        assert exercise(0) == case
        failed = observed
        print('observed', failed, flush=True)
        observed = {}
        reference = exercise(1)
        print('control', observed, flush=True)
    finally:
        p.ParentMachine = original
    raw = {'case': case, 'failed': failed, 'control': reference, 'positive': observed}
    with Path(output).open('x', encoding='utf-8') as handle:
        handle.write(json.dumps(raw, indent=2)+'\n')

if __name__=='__main__':
    if not __debug__:
        raise ValueError('Run with assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args=parser.parse_args()
    spec = importlib.util.spec_from_file_location('profile_matrix', Path(__file__).with_name('profile-matrix.py'))
    p = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p)
    assert sha(args.cp) == p.CP_SHA256
    cp = args.cp.read_bytes()
    run(cp,p.build_bundle(cp,frames=True),p,args.output)

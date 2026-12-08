"""Small independently constructed signed DAT fixtures exercise rejection paths."""
from __future__ import annotations
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

from Cryptodome.Cipher import AES
from Cryptodome.Hash import SHA256
from Cryptodome.PublicKey import RSA
from Cryptodome.Signature import pkcs1_15

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.firmware import inspect_dat
from engine import firmware

K1 = bytes.fromhex("e3b0c44298fc1c149afbf4c8996fb924")
K2 = bytes.fromhex("434589432d319010f1132727353286ce4d7ede8b9c4f7217a0e0226e0f0edc69")


def fixture(key, *, model=0x20030013, region=0, minor=0x31, major=2,
            bad_block_sum=False, last_flag=True, bad_size=None,
            header_crc=True, overlap=False, empty_firmware=False,
            extra_plain=b"", bad_padding=False, bad_header_format=False):
    header = bytearray(512)
    header[:8] = b"UDTRFIRM"
    header[12:16] = b"9999" if bad_header_format else b"0100"
    header[16] = ord('U'); header[20] = ord('N')
    header[32:34] = bytes([minor, major])
    struct.pack_into('<II', header, 36, model, region)
    struct.pack_into('<III', header, 48, 500 if overlap else 512,
                     0 if empty_firmware else 900, 0)
    struct.pack_into('<I', header, 8, zlib.crc32(header[12:]) if header_crc else 0)
    data = bytes(header) + b'A' * 900 + extra_plain
    blocks=[]
    for at in range(0,len(data),1020):
        chunk=data[at:at+1020]
        final=at+1020>=len(data)
        size=len(chunk) if bad_size is None or not final else bad_size
        flag=0x8000 if final and last_flag else 0
        b=bytearray(b'\xff'*1024)
        struct.pack_into('<H',b,2,size|flag);b[4:4+len(chunk)]=chunk
        if final and bad_padding:b[-1]=0
        checksum=sum(struct.unpack('<511H',b[2:]))&0xffff
        struct.pack_into('<H',b,0,checksum ^ (1 if bad_block_sum else 0))
        blocks.append(bytes(b))
    raw=b''.join(blocks);iv=bytes(range(16))
    cipher=AES.new(K1,AES.MODE_ECB).encrypt(raw[:512])+AES.new(K2,AES.MODE_CBC,iv).encrypt(raw[512:])
    signed=cipher+iv;sig=pkcs1_15.new(key).sign(SHA256.new(signed))
    def chunk(kind,data):return struct.pack('>I4s',len(data),kind)+data
    udid=struct.pack('>IHHB3s',1,0x0e8e,0x054c,1,b'\0'*3)
    body=b'\x89UFU\r\n\x1a\n'+chunk(b'DATV',b'\x01\0\0\0')+chunk(b'PROV',b'\x01\0\0\0')+chunk(b'UDID',udid)+chunk(b'FDAT',signed+sig)
    return body+chunk(b'DEND',struct.pack('>I',zlib.crc32(body)))


class FirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.official=RSA.generate(2048);cls.research=RSA.generate(2048);cls.other=RSA.generate(2048)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.path=self.root/'firmware.DAT'
        (self.root/'sony-original-public.pem').write_bytes(self.official.public_key().export_key())
        (self.root/'updater-research-pub.pem').write_bytes(self.research.public_key().export_key())

    def inspect(self,data):
        self.path.write_bytes(data);return inspect_dat(self.path,self.root)

    def test_official_and_research_signatures(self):
        for name,key in [('official',self.official),('research',self.research)]:
            with self.subTest(kind=name):
                blob=fixture(key);result=self.inspect(blob)
                self.assertTrue(result['ok'],result)
                self.assertEqual(result['kind'],name)
                self.assertEqual(result['sha256'],hashlib.sha256(blob).hexdigest())
                self.assertTrue(result['signature_valid']);self.assertTrue(result['checksums_valid'])
                self.assertEqual(result['version'],'2.31')
                self.assertEqual(result['model'],'ILCE-7CR')
                self.assertFalse(result['hardware_verified'])
                stability=result['file_stability']
                self.assertEqual((stability['status'],stability['stage']),('passed','complete'))
                for stage in ('pre_recheck_identity','post_recheck_identity'):
                    check=stability['identity_checks'][stage]
                    self.assertTrue(check['matched'])
                    for field in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns'):
                        self.assertEqual(check['before'][field],check['original_handle'][field])
                        self.assertEqual(check['before'][field],check['reopened_handle'][field])
                reread=stability['content_recheck']
                self.assertEqual(reread['expected_bytes'],len(blob))
                self.assertEqual(reread['bytes_read'],len(blob))
                self.assertEqual(reread['expected_sha256'],result['sha256'])
                self.assertEqual(reread['sha256_of_bytes_read'],result['sha256'])
                self.assertTrue(reread['matched'] and reread['complete'] and reread['eof'])
                self.assertEqual(reread['extra_bytes_read'],0)

    def test_signed_invalid_firmwares_refused(self):
        cases=[{'model':0x20030012},{'region':1},{'minor':0x1a},{'major':0xfa},
               {'bad_block_sum':True},{'last_flag':False},{'bad_size':1021},
               {'bad_size':0},{'header_crc':False},{'overlap':True},
               {'empty_firmware':True},{'extra_plain':b'undeclared'},
               {'bad_padding':True},{'bad_header_format':True}]
        for case in cases:
            with self.subTest(case=case):
                result=self.inspect(fixture(self.research,**case))
                self.assertFalse(result['ok'],result)
                self.assertFalse(result['checksums_valid'])

    def test_wrong_signer_refused(self):
        result=self.inspect(fixture(self.other))
        self.assertFalse(result['ok']);self.assertFalse(result['signature_valid'])

    def test_truncation_trailing_data_and_corruption_refused(self):
        good=fixture(self.research)
        cases=[b'',good[:7],good[:-1],good+b'\0',good[:100]+bytes([good[100]^1])+good[101:],
               good.replace(b'DEND',b'JUNK'),good[:8]+struct.pack('>I',0xffffffff)+good[12:]]
        for n,data in enumerate(cases):
            with self.subTest(case=n):self.assertFalse(self.inspect(data)['ok'])

    def test_signature_corruption_with_repaired_outer_crc_refused(self):
        data=bytearray(fixture(self.research));data[-20]^=1
        data[-4:]=struct.pack('>I',zlib.crc32(data[:-12]))
        result=self.inspect(data)
        self.assertFalse(result['ok']);self.assertFalse(result['signature_valid'])

    def test_missing_public_asset_refused(self):
        (self.root/'sony-original-public.pem').unlink()
        self.assertFalse(self.inspect(fixture(self.research))['ok'])

    def test_duplicate_key_assets_refused(self):
        (self.root/'sony-original-public.pem').write_bytes(self.research.public_key().export_key())
        self.assertFalse(self.inspect(fixture(self.research))['ok'])

    def test_private_key_asset_refused(self):
        (self.root/'updater-research-pub.pem').write_bytes(self.research.export_key())
        self.assertFalse(self.inspect(fixture(self.research))['ok'])

    def test_absent_file_returns_failure(self):
        self.assertFalse(inspect_dat(self.path,self.root)['ok'])

    def test_input_modified_during_verification_refused(self):
        self.path.write_bytes(fixture(self.research))
        original=firmware._decrypt_validate
        def changed(stream,parts):
            result=original(stream,parts)
            with self.path.open('r+b') as writer:
                writer.seek(0);writer.write(b'changed!')
            return result
        with patch.object(firmware,'_decrypt_validate',side_effect=changed):
            result=inspect_dat(self.path,self.root)
        self.assertFalse(result['ok']);self.assertFalse(result['checksums_valid'])
        self.assertIn('发生变化',result['message'])

    def test_content_change_refused_when_ntfs_metadata_is_unchanged(self):
        self.path.write_bytes(fixture(self.research))
        with self.path.open('rb') as handle:
            frozen = firmware.os.fstat(handle.fileno())
        original = firmware._decrypt_validate
        def changed(stream, parts):
            result = original(stream, parts)
            with self.path.open('r+b', buffering=0) as writer:
                writer.seek(0)
                writer.write(b'changed!')
            return result
        # Simulate the real NTFS case: every metadata field still looks equal
        # even though another writer has changed the bytes after validation.
        with patch.object(firmware, '_decrypt_validate', side_effect=changed), \
                patch.object(firmware.os, 'fstat', return_value=frozen):
            result = inspect_dat(self.path, self.root)
        self.assertFalse(result['ok'])
        self.assertFalse(result['checksums_valid'])
        self.assertIn('发生变化', result['message'])
        stability=result['file_stability']
        self.assertEqual(stability['status'],'failed')
        self.assertEqual(stability['stage'],'final_digest')
        self.assertEqual(stability['failure_reason'],'digest_mismatch')
        self.assertTrue(stability['identity_checks']['pre_recheck_identity']['matched'])
        self.assertNotIn('post_recheck_identity',stability['identity_checks'])
        reread=stability['content_recheck']
        self.assertEqual(reread['expected_sha256'],result['sha256'])
        self.assertEqual(reread['sha256_of_bytes_read'],hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertNotEqual(reread['sha256_of_bytes_read'],reread['expected_sha256'])
        self.assertTrue(reread['complete'] and reread['eof'])
        self.assertFalse(reread['matched'])

    def test_final_digest_recheck_is_streaming_and_checks_length(self):
        import io
        class Bounded(io.BytesIO):
            def read(self, size=-1):
                self_case.assertGreater(size, 0)
                self_case.assertLessEqual(size, firmware.BATCH)
                return super().read(size)
        self_case = self
        data = b'A' * (firmware.BATCH * 2 + 123)
        digest = hashlib.sha256(data).hexdigest()
        firmware._recheck_content(Bounded(data), len(data), digest)
        for content,reason,eof,complete in ((data+b'x','trailing_data',False,False),
                                            (data[:-1],'short_read',None,False),
                                            (b'B'+data[1:],'digest_mismatch',True,True)):
            with self.subTest(length=len(content)):
                evidence={'status':'pending'}
                with self.assertRaises(firmware.FirmwareError):
                    firmware._recheck_content(Bounded(content),len(data),digest,evidence)
                self.assertEqual(evidence['stage'],'final_digest')
                self.assertEqual(evidence['status'],'failed')
                self.assertEqual(evidence['failure_reason'],reason)
                reread=evidence['content_recheck']
                self.assertEqual(reread['bytes_read'],len(content))
                self.assertEqual(reread['sha256_of_bytes_read'],hashlib.sha256(content).hexdigest())
                self.assertEqual(reread['eof'],eof)
                self.assertEqual(reread['complete'],complete)
                self.assertFalse(reread['matched'])

    def test_ctime_only_change_before_recheck_retains_failed_identity_evidence(self):
        from types import SimpleNamespace
        self.path.write_bytes(fixture(self.research))
        actual=firmware.os.fstat
        calls=0
        def changed(fd):
            nonlocal calls
            calls+=1
            observed=actual(fd)
            values={name:getattr(observed,name) for name in dir(observed) if name.startswith('st_')}
            if calls>=2:
                values['st_ctime_ns']+=1
            return SimpleNamespace(**values)
        with patch.object(firmware.os,'fstat',side_effect=changed):
            result=inspect_dat(self.path,self.root)
        self.assertFalse(result['ok'] or result['checksums_valid'])
        self.assertTrue(result['signature_valid'])
        evidence=result['file_stability']
        self.assertEqual((evidence['status'],evidence['stage']),('failed','pre_recheck_identity'))
        self.assertEqual(evidence['failure_reason'],'identity_mismatch')
        self.assertIsNone(evidence['content_recheck'])
        check=evidence['identity_checks']['pre_recheck_identity']
        self.assertFalse(check['matched'])
        self.assertEqual(check['original_handle']['st_ctime_ns'],check['before']['st_ctime_ns']+1)
        self.assertEqual(check['reopened_handle']['st_ctime_ns'],check['before']['st_ctime_ns']+1)
        self.assertEqual(result['sha256'],hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_ctime_only_change_after_recheck_retains_successful_digest_evidence(self):
        from types import SimpleNamespace
        self.path.write_bytes(fixture(self.research))
        actual=firmware.os.fstat
        calls=0
        def changed(fd):
            nonlocal calls
            calls+=1
            observed=actual(fd)
            values={name:getattr(observed,name) for name in dir(observed) if name.startswith('st_')}
            if calls>=4:
                values['st_ctime_ns']+=1
            return SimpleNamespace(**values)
        with patch.object(firmware.os,'fstat',side_effect=changed):
            result=inspect_dat(self.path,self.root)
        self.assertFalse(result['ok'] or result['checksums_valid'])
        evidence=result['file_stability']
        self.assertEqual((evidence['status'],evidence['stage']),('failed','post_recheck_identity'))
        self.assertEqual(evidence['failure_reason'],'identity_mismatch')
        self.assertTrue(evidence['identity_checks']['pre_recheck_identity']['matched'])
        self.assertFalse(evidence['identity_checks']['post_recheck_identity']['matched'])
        self.assertTrue(evidence['content_recheck']['matched'])
        self.assertTrue(evidence['content_recheck']['eof'])
        self.assertEqual(evidence['content_recheck']['sha256_of_bytes_read'],result['sha256'])

    def test_atime_only_change_is_recorded_without_changing_identity_policy(self):
        from types import SimpleNamespace
        self.path.write_bytes(fixture(self.research))
        actual=firmware.os.fstat
        calls=0
        def changed(fd):
            nonlocal calls
            calls+=1
            observed=actual(fd)
            values={name:getattr(observed,name) for name in dir(observed) if name.startswith('st_')}
            values['st_atime_ns']=123+calls
            return SimpleNamespace(**values)
        with patch.object(firmware.os,'fstat',side_effect=changed):
            result=inspect_dat(self.path,self.root)
        self.assertTrue(result['ok'],result)
        check=result['file_stability']['identity_checks']['pre_recheck_identity']
        self.assertEqual(check['before']['st_atime_ns'],124)
        self.assertEqual(check['original_handle']['st_atime_ns'],125)
        self.assertEqual(check['reopened_handle']['st_atime_ns'],126)
        self.assertTrue(check['matched'])

    def test_path_stat_timestamp_semantics_do_not_cause_false_rejection(self):
        self.path.write_bytes(fixture(self.research))
        actual = Path.stat
        target = self.path
        def mixed_api(path, **kwargs):
            result = actual(path, **kwargs)
            if path == target:
                # Simulate Windows path.stat returning birthtime as ctime while
                # fstat returns ChangeTime; all other identity fields agree.
                from types import SimpleNamespace
                values = {name: getattr(result, name) for name in dir(result) if name.startswith('st_')}
                values['st_ctime_ns'] = result.st_ctime_ns - 1_000_000
                values['st_ctime'] = values['st_ctime_ns'] / 1e9
                return SimpleNamespace(**values)
            return result
        with patch.object(Path, 'stat', mixed_api):
            result = inspect_dat(self.path, self.root)
        self.assertTrue(result['ok'], result)

    def test_reopened_path_file_identity_mismatch_refused(self):
        from types import SimpleNamespace
        self.path.write_bytes(fixture(self.research))
        actual = firmware.os.fstat
        original_fd = None
        def changed(fd):
            nonlocal original_fd
            result = actual(fd)
            if original_fd is None:
                original_fd = fd
            if fd != original_fd:
                return SimpleNamespace(st_dev=result.st_dev, st_ino=result.st_ino+1,
                    st_size=result.st_size, st_mtime_ns=result.st_mtime_ns,
                    st_ctime_ns=result.st_ctime_ns)
            return result
        with patch.object(firmware.os, 'fstat', side_effect=changed):
            result = inspect_dat(self.path, self.root)
        self.assertFalse(result['ok'])
        self.assertIn('发生变化', result['message'])

    def test_replaced_input_path_refused(self):
        self.path.write_bytes(fixture(self.research))
        original=firmware._decrypt_validate
        def replaced(stream,parts):
            result=original(stream,parts)
            replacement=self.root/'replacement.DAT'
            replacement.write_bytes(fixture(self.official))
            replacement.replace(self.path)
            return result
        with patch.object(firmware,'_decrypt_validate',side_effect=replaced):
            self.assertFalse(inspect_dat(self.path,self.root)['ok'])


if __name__=='__main__':unittest.main()

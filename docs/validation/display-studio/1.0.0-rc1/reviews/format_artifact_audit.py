"""Read original native artifacts without executing tests, programs or device I/O."""
from pathlib import Path, PurePosixPath
from collections import Counter
import base64, hashlib, io, json, math, re, struct, zipfile
import xml.etree.ElementTree as ET
from PIL import Image, ImageCms

ROOT = Path(__file__).resolve().parents[1]
H = lambda b: hashlib.sha256(b).hexdigest()
G = lambda b: hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()

def unique(pairs):
    out = {}
    for k, v in pairs:
        assert k not in out, ('duplicate JSON key', k)
        out[k] = v
    return out

def J(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda s: (_ for _ in ()).throw(ValueError(s)))

def safe(z):
    names = z.namelist()
    assert len(names)==len(set(names)) and len(names)<20000
    assert sum(x.file_size for x in z.infolist())<2*1024**3
    for i in z.infolist():
        p=PurePosixPath(i.filename)
        assert i.orig_filename==i.filename==p.as_posix() and not p.is_absolute()
        assert '..' not in p.parts and '\\' not in i.filename and not i.is_dir()
        assert (i.external_attr>>16 & 0o170000)!=0o120000 and not i.flag_bits&1
    assert z.testzip() is None
    return set(names)

def included(n):
    return (n.startswith(('display_studio/','tools/display_calibration/','licenses/display-studio/'))
        or n.startswith(('engine/vendor/fwtool/archive/','engine/vendor/fwtool/io/','engine/vendor/fwtool/util/','engine/vendor/fwtool/lz77/'))
        or n.startswith(('tests/test_display_','tests/research/test_display_')) and n.endswith('.py')
        or n.startswith('scripts/') and 'display_studio' in PurePosixPath(n).name
        or n.startswith(('docs/DISPLAY-STUDIO','docs/examples/display/','research/display-calibration/'))
        or n in {'requirements-display-core.txt','requirements-display-studio.txt','requirements-display-studio-build.txt',
           'requirements-display-fixtures.txt','requirements-display-research.txt','.github/workflows/display-studio.yml',
           '.github/workflows/publish-display-studio.yml','scripts/bin_studio_release.py','scripts/fetch_bin_studio_inputs.py',
           'bin_studio/LICENSE.txt','tests/conftest.py','tests/__init__.py','tools/__init__.py','LICENSE','.gitignore',
           'research/sd-lut/2.70/cp_components.json','scripts/extract_sd_firmware.py','scripts/audit_firmware_270.py',
           'engine/firmware.py','engine/vendor/fwtool/__init__.py','assets/sony-original-public.pem','assets/updater-research-pub.pem',
           'licenses/LICENSE.GPL3','licenses/NOTICE.txt','licenses/pycryptodomex/LICENSE.rst'})

GUI={'window_created','rear_lcd_target_visible','neutral_preview_identity','parameters_edited','project_saved_and_reopened',
     'patches_generated','measurements_compared','report_exported','invalid_input_rejected','existing_output_preserved',
     'offline_scope_visible','screenshot_saved','firmware_identity_panel_readonly'}
NATIVE={'window_created','firmware_pair_verified','candidate_exported_via_gui','candidate_inputs_preserved','candidate_report_bound',
        'project_parameters_preserved','restored_via_gui','restored_cp_byte_exact','existing_outputs_preserved',
        'corrupt_candidate_rejected','research_scope_visible','screenshot_saved'}
LOCK={'PySide6-Essentials':'6.10.2','shiboken6':'6.10.2','numpy':'2.5.5','scipy':'1.18.1','Pillow':'13.0.0','pyinstaller':'6.22.3'}

def junit(raw, count, expected_modules, fixed=None):
    root=ET.fromstring(raw); cases=list(root.iter('testcase')); suites=list(root.iter('testsuite'))
    assert len(cases)==count and suites
    assert sum(int(s.attrib['tests']) for s in suites)==count
    for k,e in [('failures','failure'),('errors','error'),('skipped','skipped')]:
        assert sum(int(s.get(k,0)) for s in suites)==0 and not list(root.iter(e))
    ids=sorted((c.attrib['classname'],c.attrib['name']) for c in cases)
    def module(m):
        matches=[part for part in m.split('.') if part in expected_modules]
        assert len(matches)==1
        return matches[0]
    assert len(set(ids))==count and {module(m) for m,n in ids}==set(expected_modules)
    normalized=sorted([{'module':module(m),'name':n} for m,n in ids],key=lambda x:(x['module'],x['name']))
    if fixed is not None: assert normalized==fixed
    return {'tests':count,'failures':0,'errors':0,'skipped':0,'unique':True,
            'case_identity_sha256':H(json.dumps(ids,sort_keys=True,separators=(',',':')).encode()),
            'modules':dict(sorted(Counter(x['module'] for x in normalized).items())),'xml_sha256':H(raw)}

def licenses(source, manifest, prefix):
    files={n.removeprefix('licenses/display-studio/'):b for n,b in source.items() if n.startswith('licenses/display-studio/')}
    assert len(files)==10
    for n,b in files.items():
        p=manifest[prefix+'upstream-notices/'+n]
        assert p['type']=='file' and p['bytes']==len(b) and p['sha256']==H(b)
    d=J(files['Qt6-SOURCES.json']); assert d['version']=='6.10.2' and len(d['files'])==196
    attrs={}
    for n in ('PySide6-THIRD-PARTY-ATTRIBUTIONS.json','Qt6-THIRD-PARTY-ATTRIBUTIONS.json'):
        for a in J(files[n])['records']:attrs[(a['repository'],a['path'])]=a
    assert len(attrs)==80
    refs={(f['repository'],f['path']):f for f in d['files']}
    for f in refs.values():
        b=(files[f['bundle_file']][f['payload_offset']:f['payload_offset']+f['payload_bytes']] if 'payload_offset' in f
           else attrs[(f['repository'],f['path'])]['original_utf8'].encode())
        assert len(b)==f['bytes'] and H(b)==f['sha256'] and G(b)==f['git_blob']
    for a in attrs.values():
        for lf in a['referenced_license_files']:
            f=refs[(a['repository'],lf['path'])]
            assert f['sha256']==lf['sha256'] and f['git_blob']==lf['git_blob']
    py=files['Python-3.12-LICENSE.txt']; assert G(py)==d['python']['git_blob'] and H(py)==d['python']['sha256']
    for relative,src in [('A7CR-Display-Studio-LICENSE.txt','display_studio/LICENSE.txt'),('Shared-build-helper-LICENSE.txt','bin_studio/LICENSE.txt')]:
        assert manifest[prefix+relative]['sha256']==H(source[src])
    return {'source_notices':10,'source_files_verified':196,'attribution_files_verified':80,
            'all_referenced_license_texts_present':True,'bundled_notice_bytes_match_source':True,
            'notice_sha256':H(files['NOTICE.md']),'qt_sources_sha256':H(files['Qt6-SOURCES.json']),
            'wheel_provenance_sha256':H(files['WHEEL-PROVENANCE.json'])}

def patch_images(v,prefix):
    m=J(v.read(prefix+'manifest.json'));assert len(m['patches'])==30 and len(m['files'])==61
    assert m['reference_space']=='sRGB' and m['camera_playback_verified'] is False and m['display_calibration_verified'] is False
    assert {n.removeprefix(prefix) for n in v.namelist() if n.startswith(prefix)}==set(m['files'])|{'manifest.json'}
    expected_images=[]
    for p in m['patches']:
        assert len(p['files'])==2
        for n in p['files']:
            assert m['files'][n]['requested_rgb']==p['rgb'];expected_images.append(n)
    assert len(expected_images)==len(set(expected_images))==60
    pixels={}
    for n,rec in m['files'].items():
        b=v.read(prefix+n);assert len(b)==rec['bytes'] and H(b)==rec['sha256']
        if rec['kind']=='image':
            with Image.open(io.BytesIO(b)) as im:
                im.load();assert im.mode=='RGB' and list(im.size)==m['size']==rec['size'] and im.format==rec['format']
                assert H(im.info['icc_profile'])==m['icc_profile']['sha256']
                center=list(im.getpixel((im.width//2,im.height//2)));assert center==rec['decoded_center_rgb']
                t=0 if im.format=='PNG' else 3
                assert all(abs(x-y)<=t for x,y in zip(center,rec['requested_rgb']))
                assert all(hi-lo<=1 and abs(lo-center[i])<=1 for i,(lo,hi) in enumerate(im.getextrema()))
                pixels[n]=H(im.tobytes())
    icc=v.read(prefix+m['icc_profile']['file']); assert H(icc)==m['icc_profile']['sha256']
    assert 'sRGB' in ImageCms.getProfileName(ImageCms.ImageCmsProfile(io.BytesIO(icc)))
    normalized_icc=bytearray(icc);normalized_icc[40:44]=bytes(4);normalized_icc[84:100]=bytes(16)
    return {'images':60,'decoded_color_and_uniformity_verified':True,'profile_verified':True,
            'decoded_pixels_identity_sha256':H(json.dumps(pixels,sort_keys=True,separators=(',',':')).encode()),
            'icc_profile_sha256':H(icc),'icc_platform':icc[40:44].decode(),
            'icc_without_platform_and_id_sha256':H(normalized_icc),
            'manifest_sha256':H(v.read(prefix+'manifest.json')),'colors':[{'id':x['id'],'rgb':x['rgb']} for x in m['patches']]}

def close_numbers(a,b):
    if type(a) in (float,int) and type(b) in (float,int):return math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-10)
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(close_numbers(a[k],b[k]) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(close_numbers(x,y) for x,y in zip(a,b))
    return a==b

def review(platform,context,remote):
    path=ROOT/(platform+'-reviewed.zip'); raw=path.read_bytes(); api=next(a for a in remote['artifacts'] if a['id']==context['artifacts'][platform]['id'])
    assert {k:api[k] for k in ('id','name','digest')}==context['artifacts'][platform]
    assert len(raw)==api['size_in_bytes'] and 'sha256:'+H(raw)==api['digest'] and api['expired'] is False
    assert api['workflow_run']['head_sha']==context['source_commit'] and api['workflow_run']['id']==context['build_run_id']
    out={'artifact':{**context['artifacts'][platform],'bytes':len(raw)},'source_commit':context['source_commit']}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=safe(z);assert len(names)==(6 if platform=='macos' else 7)
        sums={}
        for line in z.read('SHA256SUMS.txt').decode().splitlines():
            digest,name=line.split('  ',1);assert name not in sums;sums[name]=digest
        assert set(sums)==names-{'SHA256SUMS.txt'}
        for n,h in sums.items():assert H(z.read(n))==h
        validation=next(n for n in names if n.endswith('-validation.zip'));sourcezip=next(n for n in names if n.endswith('-source.zip'))
        inputs=next(n for n in names if n.endswith('-inputs-2.70.zip'))
        with zipfile.ZipFile(io.BytesIO(z.read(sourcezip))) as s:
            safe(s);source={n.removeprefix('A7CR-Display-Studio-source/'):s.read(n) for n in s.namelist()}
        expected={n:h for n,h in remote['git_tree']['files'].items() if included(n)}
        assert len(source)==110 and set(source)==set(expected)
        assert all(G(b)==expected[n] for n,b in source.items())
        with zipfile.ZipFile(io.BytesIO(z.read(inputs))) as inp:
            assert safe(inp)=={'A7CR-display-inputs-2.70/'+n for n in ('cpapp-b.bin','appFw.so','fixtures.json')}
            cp=inp.read('A7CR-display-inputs-2.70/cpapp-b.bin');ap=inp.read('A7CR-display-inputs-2.70/appFw.so')
            assert H(cp)=='1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943'
            assert H(ap)=='005f129913e7aa4aa31bc93faf9ef9c8ad41c1a933fc74b3c2d5f5f5651786a8'
        with zipfile.ZipFile(io.BytesIO(z.read(validation))) as v:
            safe(v);prov=J(v.read('provenance.json'));result=J(v.read('result.json'));env=J(v.read('environment.json'))
            assert prov['source_stable'] and prov['source_test_scope_verified'] and prov['external_pytest_plugins_disabled']
            for d in (prov,result,env):assert d['source_commit']==context['source_commit'] and d['source_dirty'] is False and d['camera_io'] is False
            assert result['ok'] is True and env['python']=='3.12.10'
            for n,b in source.items():assert prov['source_tree'][n]['sha256']==H(b) and prov['source_tree'][n]['bytes']==len(b)
            assert set(prov['source_tree'])==set(source)
            modules=sorted(PurePosixPath(n).stem for n in source if n.startswith('tests/test_display_') and n.endswith('.py'))
            assert len(modules)==9 and prov['test_files']==sorted(n for n in source if n.startswith('tests/test_display_') and n.endswith('.py'))
            fixed=J(source['research/display-calibration/ci-test-cases.json'])['groups']
            out['tests']=junit(v.read('pytest.xml'),220,modules)
            out['consumer_audit']=junit(v.read('consumer-audit.xml'),4,['test_display_consumer_audit'],fixed['audit']['cases'])
            out['consumer_replay']=junit(v.read('consumer-replay.xml'),62,['test_display_consumer','test_display_consumer_controls'],fixed['replay']['cases'])
            for key in ('tests','consumer_audit','consumer_replay'):
                assert all(prov[key][k]==result[key][k]==out[key][k] for k in ('tests','failures','errors','skipped'))
            out['stderr']={}
            for n in ('tests.stderr.txt','consumer-audit.stderr.txt','consumer-replay.stderr.txt'):
                b=v.read(n);out['stderr'][n]={'bytes':len(b),'sha256':H(b),'access_violation_diagnostics':b.count(b'Windows fatal exception: access violation')}
            manifest=J(v.read('package/package-manifest.json'));prefix='Contents/Resources/licenses/' if platform=='macos' else '_internal/licenses/'
            out['licenses']=licenses(source,manifest,prefix)
            deps=env['dependencies'];assert {n:d['version'] for n,d in deps.items()}==LOCK
            for n,d in deps.items():
                assert d['files'] or n in ('PySide6-Essentials','shiboken6')
                for p in d['files']:assert manifest[prefix+p]['type']=='file' and manifest[prefix+p]['bytes']>0
            out['dependencies']={n:d['version'] for n,d in deps.items()}
            for n,d in manifest.items():assert not any(x in n.lower() for x in ('/unicorn/','/capstone/','/ziglang/','/cryptodome/'))
            package=J(v.read('package/result.json'));assert package==result['package_verification'] and package['ok'] is True
            assert all(package[k] is False for k in ('developer_id_signed','apple_notarized','authenticode_signed'))
            binaries=J(v.read('package/host-binaries.json'));assert len(binaries)==package['native_runtime_files']
            for b in binaries:
                assert b['architecture']==('arm64' if platform=='macos' else 'AMD64') and manifest[b['path']]['sha256']==b['sha256']
                if platform=='macos':assert all(tuple(map(int,n.split('.'))) <= (15,0) for n in b['minimum_macos'])
            out['native_binaries']={'count':len(binaries),'architecture':binaries[0]['architecture'],'manifest_hashes_verified':True}
            for native,base,reportname in ((False,'package/frozen/中文 self-test output/','result.json'),(True,'package/native/中文 native output/','result.native.json')):
                report=J(v.read(base+reportname));assert report['ok'] and report['frozen'] and report['qt_version']=='6.10.2'
                assert report['qt_platform']==('cocoa' if platform=='macos' else 'windows') and report['camera_io'] is False
                assert report['hardware_acceptance']=='pending' and report['actual_camera_accuracy_verified'] is False
                checks=report['native_checks' if native else 'checks'];assert set(checks)==(NATIVE if native else GUI) and all(checks.values())
            out['gui']={'frozen':True,'qt_version':'6.10.2','platform':'cocoa' if platform=='macos' else 'windows','normal_checks':13,'native_checks':12}
            base='package/frozen/中文 self-test output/'
            out['patches']=patch_images(v,base+'patches/')
            out['project_sha256']=H(v.read(base+'project.a7crdisplay'));out['measurement']=J(v.read(base+'comparison.json'))
            assert out['measurement']['display_studio_context']['actual_camera_accuracy_verified'] is False
            base='package/native/中文 native output/';native=J(v.read('package/native/result.json'))
            for name,entry in native['outputs'].items():
                b=v.read(base+entry['path']);assert len(b)==entry['bytes'] and H(b)==entry['sha256']
            candidate=v.read(base+'candidate/cpapp-display-research.bin');record=J(v.read(base+'candidate/RESTORE.json'))
            assert record['candidate_cp_sha256']==H(candidate) and record['source_cp_sha256']==H(cp) and record['source_ap_sha256']==H(ap)
            restored=bytearray(candidate);previous=0
            for p in sorted(record['patches'],key=lambda p:p['file_offset']):
                start=p['file_offset'];end=start+p['bytes'];before=base64.b64decode(p['before_base64'],validate=True)
                assert start>=previous and len(before)==p['bytes'] and cp[start:end]==before and H(candidate[start:end])==p['after_sha256']
                restored[start:end]=before;previous=end
            assert bytes(restored)==cp==v.read(base+'cpapp-restored.bin')
            report=J(v.read(base+'candidate/REPORT.json'));assert report==native['candidate_report']
            assert report['dat_created'] is False and report['firmware_installed'] is False and report['hardware_acceptance']=='pending'
            assert report['consumer']['resource_sha256']==H(source['tools/display_calibration/resources/consumer-thumb-v1.bin'])
            for n,h in report['consumer']['source_sha256'].items():assert H(source['tools/display_calibration/'+n])==h
            out['native_outputs']={k:{p:e[p] for p in ('bytes','sha256')} for k,e in native['outputs'].items()}
            out['restoration']={'independent_record_application_byte_exact':True,'patch_records':len(record['patches']),'restored_sha256':H(cp),'source_ap_preserved':True}
            if platform=='macos':
                dmg=next(n for n in names if n.endswith('.dmg'));assert package['tested_dmg']=={'bytes':len(z.read(dmg)),'sha256':H(z.read(dmg))}
                assert package['dmg_verified'] and package['dmg_application_byte_exact']
                out['package_binding']={'tested_dmg_sha256':H(z.read(dmg)),'native_host_dmg_byte_exact':True,'independently_mounted_by_this_reviewer':False}
            else:
                portable=next(n for n in names if n.endswith('-portable.zip'))
                with zipfile.ZipFile(io.BytesIO(z.read(portable))) as pz:
                    assert safe(pz)=={'A7CR Display Studio/'+n for n in manifest}
                    for n,m in manifest.items():
                        b=pz.read('A7CR Display Studio/'+n);assert m['type']=='file' and len(b)==m['bytes'] and H(b)==m['sha256']
                    assert J(pz.read('A7CR Display Studio/'+prefix+'DEPENDENCIES.json'))==deps
                    assert pz.read('A7CR Display Studio/'+prefix+'NSIS.txt')
                install=J(v.read('installer/result.json'));setup=next(n for n in names if n.endswith('-Setup.exe'))
                assert install['tested_installer']=={'bytes':len(z.read(setup)),'sha256':H(z.read(setup))}
                assert install==result['installer_verification'] and install['ok'] and install['installed_payload_byte_exact']
                for kind in ('frozen','native'):
                    r=J(v.read(f'installer/installed-{kind}/result.json'));assert r['frozen'] and r['ok'] and r['source_commit']==context['source_commit']
                for k,e in native['outputs'].items():assert H(v.read('installer/installed-native/中文 native output/'+e['path']))==e['sha256']
                assert patch_images(v,'installer/installed-frozen/中文 self-test output/patches/')['colors']==out['patches']['colors']
                out['package_binding']={'portable_file_count':len(manifest),'portable_all_bytes_match_manifest':True,
                    'tested_setup_sha256':H(z.read(setup)),'installed_payload_byte_exact':True,'installed_native_outputs_byte_exact':True}
            out['source']={'files':110,'all_remote_git_blobs_match':True,'tree_identity_sha256':H(json.dumps({n:H(b) for n,b in sorted(source.items())},sort_keys=True,separators=(',',':')).encode())}
    return out

context=J((ROOT/'review-context.json').read_bytes());remote=J((ROOT/'reviews/format-remote-metadata.json').read_bytes())
jobs=J((ROOT/'reviews/format-remote-jobs.json').read_bytes())['jobs']
assert remote['run']['id']==context['build_run_id'] and remote['run']['head_sha']==context['source_commit']
assert remote['run']['status']=='completed' and remote['run']['conclusion']=='success' and remote['git_tree']['truncated'] is False
assert len(jobs)==2 and all(j['conclusion']=='success' and all(s['conclusion']=='success' for s in j['steps']) for j in jobs)
results={p:review(p,context,remote) for p in ('macos','windows')}
a,b=results.values()
for k in ('source','dependencies','licenses','native_outputs','project_sha256'):
    assert a[k]==b[k],k
for k in ('tests','consumer_audit','consumer_replay'):assert a[k]['case_identity_sha256']==b[k]['case_identity_sha256']
assert a['patches']['colors']==b['patches']['colors']
assert a['patches']['decoded_pixels_identity_sha256']==b['patches']['decoded_pixels_identity_sha256']
assert a['patches']['icc_without_platform_and_id_sha256']==b['patches']['icc_without_platform_and_id_sha256']
assert close_numbers(a['measurement'],b['measurement'])
for r in results.values():r.pop('measurement');r['patches'].pop('colors')
report={'schema':'a7cr-display-independent-format-audit/1','source_commit':context['source_commit'],'build_run_id':context['build_run_id'],
        'artifacts':context['artifacts'],'checks_complete':True,'approval_pending_windows_diagnostic_review':True,
        'camera_io':False,'hardware_acceptance':'pending','cross_platform_source_outputs_and_test_identities_equal':True,
        'patch_encoding_difference':'ICC primary-platform header is APPL on macOS and MSFT on Windows, with corresponding profile ID; all other ICC bytes and all 60 complete decoded RGB pixel arrays match; encoded file/manifest SHA need not match',
        'platforms':results,'method':'Original API-digest-bound ZIPs parsed without executing programs or tests; direct JSON/XML/source/license/image/restoration checks independent of publisher helper'}
(ROOT/'reviews/format-artifact-checks.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,sort_keys=True)+'\n')
print(json.dumps({'checks_complete':True,'source_files':110,'tests':[220,4,62],'cross_platform_equal':True,
                  'report_sha256':H((ROOT/'reviews/format-artifact-checks.json').read_bytes())}))

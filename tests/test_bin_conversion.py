"""Known-answer formats, strict rejection and independent numerical probes."""
import hashlib,itertools,json,struct
from pathlib import Path
import numpy as np
import pytest
from bin_studio.conversion import (ConversionCancelled,apply_source_to_rgb,compile_profile,convert_file,
    load_profile,load_profile_bytes,preview_table)
from bin_studio.conversion.color import convert_space
from bin_studio.conversion.dcp import DcpProfile,tiff_tags
from bin_studio.conversion.fit import decode,encode,model
from tools.sd_lut import a7cr6


def cube3(fn=lambda p:p,n=2,headers=''):
    lines=[headers,f'LUT_3D_SIZE {n}']
    for b,g,r in itertools.product(np.linspace(0,1,n),repeat=3):
        lines.append(' '.join(format(float(x),'.16g') for x in fn(np.array([r,g,b]))))
    return ('\n'.join(lines)+'\n').encode()


def dcp_bytes(tags,endian='<'):
    """Tiny independent TIFF fixture author; caller provides raw field payloads."""
    count=len(tags);offset=8+2+count*12+4
    result=bytearray((b'II' if endian=='<' else b'MM')+struct.pack(endian+'HIH',0x4352,8,count));payload=bytearray()
    for tag,kind,n,data in tags:
        result.extend(struct.pack(endian+'HHI',tag,kind,n))
        if len(data)<=4:result.extend(data.ljust(4,b'\0'))
        else:result.extend(struct.pack(endian+'I',offset+len(payload)));payload.extend(data)
    result.extend(bytes(4));result.extend(payload);return bytes(result)


def tone_fixture(points=(0,0,1,1),endian='<',extras=()):
    return dcp_bytes([(50940,11,len(points),struct.pack(endian+str(len(points))+'f',*points)),*extras],endian)


def look_fixture(*,hue=60.,scale=1.,encoding=0,nv=1,endian='<'):
    # One hue bin, two saturation bins. Neutral value scale stays one.
    table=[]
    for v in range(nv):table.extend((0.,1.,1.,hue*v if nv>1 else hue,1.,scale))
    tags=[(50981,4,3,struct.pack(endian+'3I',1,2,nv)),
          (50982,11,len(table),struct.pack(endian+str(len(table))+'f',*table)),
          (51108,4,1,struct.pack(endian+'I',encoding))]
    return dcp_bytes(tags,endian)


def test_cube_red_fastest_affine_known_answer():
    p=load_profile_bytes(cube3(lambda x:[.1+.2*x[2],.3*x[0],.2+.4*x[1]],3),'cube')
    inputs=np.array([[0,0,0],[.25,.75,.5],[1,1,1]])
    np.testing.assert_allclose(p.renderer.sample(inputs),[[.1,0,.2],[.2,.075,.5],[.3,.3,.6]],atol=2e-15)


@pytest.mark.parametrize('point',[(.8,.5,.2),(.8,.2,.5),(.5,.8,.2),(.2,.8,.5),(.5,.2,.8),(.2,.5,.8),(.4,.4,.4)])
def test_cube_tetrahedra_differ_from_trilinear(point):
    p=load_profile_bytes(cube3(lambda x:[float(np.all(x==1))]*3),'cube')
    np.testing.assert_allclose(p.renderer.sample([point])[0],[min(point)]*3,atol=1e-15)


def test_cube_1d_domains_and_clamp():
    p=load_profile_bytes(b'LUT_1D_SIZE 3\nDOMAIN_MIN -1 0 1\nDOMAIN_MAX 1 2 3\n0 .1 .2\n.2 .4 .6\n1 .8 .9\n','cube')
    np.testing.assert_allclose(p.renderer.sample([[0,1,2],[-3,-3,-3],[3,3,4]]),[[.2,.4,.6],[0,.1,.2],[1,.8,.9]])


def test_cube_resolve_shaper_is_applied_before_cube():
    body=cube3(lambda x:[x[2],x[1],x[0]]).decode().splitlines()[2:]
    raw=('LUT_1D_SIZE 2\nLUT_3D_SIZE 2\nLUT_1D_INPUT_RANGE 0 2\nLUT_3D_INPUT_RANGE 0 1\n0 0 0\n1 1 1\n'+'\n'.join(body)+'\n').encode()
    p=load_profile_bytes(raw,'cube')
    np.testing.assert_allclose(p.renderer.sample([[1,.5,.25]]),[[.125,.25,.5]])


def test_cube_title_hash_and_bom(tmp_path):
    raw=b'\xef\xbb\xbfTITLE "A # filter"\r\nLUT_1D_SIZE 2\r\n0 0 0 # data\r\n1 1 1\r\n'
    path=tmp_path/'input.CUBE';path.write_bytes(raw);p=load_profile(path)
    assert p.metadata['title']=='A # filter'
    assert p.metadata['sha256']==hashlib.sha256(raw).hexdigest()
    assert p.metadata['filename']=='input.CUBE'
    assert str(tmp_path) not in json.dumps(p.metadata)


@pytest.mark.parametrize('raw',[
    b'',b'LUT_3D_SIZE 1\n',b'LUT_3D_SIZE 130\n',b'LUT_1D_SIZE 65537\n',
    b'LUT_1D_SIZE 2\n0 0 0\n',b'LUT_1D_SIZE 2\n0 0 0\n1 1 1\n2 2 2\n',
    b'LUT_1D_SIZE 2\n0 0 0\nTITLE "late"\n1 1 1\n',
    b'LUT_1D_SIZE 2\nLUT_1D_SIZE 2\n0 0 0\n1 1 1\n',
    b'LUT_1D_SIZE 2\nDOMAIN_MAX 0 1 1\n0 0 0\n1 1 1\n',
    b'LUT_1D_SIZE 2\nDOMAIN_MIN nan 0 0\n0 0 0\n1 1 1\n',
    b'LUT_1D_SIZE 2\n0 0 0\ninf 1 1\n',
    b'LUT_1D_SIZE 2\n0 0 0\n1e999 1 1\n',
    b'LUT_1D_SIZE 2\n0 0 0\n1_0 1 1\n',
    b'LUT_1D_SIZE 2\nLUT_3D_INPUT_RANGE 0 1\n0 0 0\n1 1 1\n',
    b'LUT_1D_SIZE 2\nDOMAIN_MIN 0 0 0\nLUT_1D_INPUT_RANGE 0 1\n0 0 0\n1 1 1\n',
    b'LUT_1D_SIZE 2\nDOMAIN_MIN 0 0 0\nLUT_3D_SIZE 2\n'+b'0 0 0\n'*10,
    b'TITLE "unterminated\nLUT_1D_SIZE 2\n0 0 0\n1 1 1\n',
    b'LUT_1D_SIZE 2\n0 0 0\n'+b'1'*4097+b' 0 0\n',
    b'\xff\x00',b'EXEC command now\n',
])
def test_cube_malformed_rejected(raw):
    with pytest.raises(ValueError):load_profile_bytes(raw,'cube')


@pytest.mark.parametrize('endian',['<','>'])
def test_dcp_identity_and_endianness(endian):
    p=load_profile_bytes(tone_fixture(endian=endian),'dcp')
    samples=np.array([[0,0,0],[1,1,1],[.7,.2,.4],[.02,.5,.1]])
    np.testing.assert_allclose(apply_source_to_rgb(p,samples),samples,atol=3e-14)
    assert not p.metadata['full_adobe_renderer']


def test_dcp_known_hue_shift_in_prophoto():
    p=DcpProfile(look_fixture(hue=60))
    np.testing.assert_allclose(p.render_prophoto([[1,0,0],[0,1,0],[0,0,1],[.4,.4,.4]]),
        [[1,1,0],[0,1,1],[1,0,1],[.4,.4,.4]],atol=2e-15)


def test_dcp_25d_encoding_is_inapplicable():
    p=DcpProfile(look_fixture(hue=0,scale=2,encoding=1,nv=1))
    np.testing.assert_allclose(p.render_prophoto([[.4,0,0]]),[[.8,0,0]],atol=1e-15)
    assert p.metadata['encoding_ignored_for_2_5d']


def test_dcp_value_axis_srgb_encoding_known_point():
    p=DcpProfile(look_fixture(hue=90,encoding=1,nv=2))
    # IEC sRGB encoded linear 0.25 is 0.5370987304831942.
    assert p.lookup([[0,1,.25]])[0,0]==pytest.approx(90*.5370987304831942,abs=1e-12)


def test_dcp_camera_matrices_are_not_used():
    extras=[(50708,2,9,b'Foreign\0\0'),(50721,10,9,struct.pack('<18i',*([999,1]*9))),
            (50937,4,3,struct.pack('<3I',2,2,1))]
    p=load_profile_bytes(tone_fixture(extras=extras),'dcp')
    np.testing.assert_allclose(apply_source_to_rgb(p,[[.2,.4,.6]]),[[.2,.4,.6]],atol=1e-14)
    assert 50721 in p.metadata['ignored_calibration_tags'] and 50937 in p.metadata['ignored_calibration_tags']


def test_dcp_rejects_matrix_only():
    p=dcp_bytes([(50721,10,9,struct.pack('<18i',*([1,1]*9)))])
    with pytest.raises(ValueError,match='no supported'):load_profile_bytes(p,'dcp')


@pytest.mark.parametrize('endian',['<','>'])
@pytest.mark.parametrize('hint',[-1.,0.,.5,1.])
def test_dcp_sdr_dynamic_range_is_opaque_big_endian(endian,hint):
    # This byte fixture is independent of the outer TIFF endian marker.
    extra=(52551,7,8,b'\x00\x01\x00\x00'+struct.pack('>f',hint))
    p=load_profile_bytes(tone_fixture(endian=endian,extras=[extra]),'dcp')
    assert p.metadata['dynamic_range']['hint_max_output_value']==hint
    assert p.metadata['dynamic_range']['range']=='sdr'
    assert p.metadata['validated_tag_ids']==[52551]
    np.testing.assert_allclose(apply_source_to_rgb(p,[[.2,.4,.6]]),[[.2,.4,.6]],atol=1e-14)


@pytest.mark.parametrize('extra',[
    (52551,7,8,b'\x00\x01\x00\x01\x40\x80\x00\x00'),  # HDR, max 4
    (52551,7,8,b'\x00\x02\x00\x00\x3f\x80\x00\x00'),  # unknown version
    (52551,7,8,b'\x00\x01\x00\x02\x3f\x80\x00\x00'),  # unknown mode
    (52551,7,8,struct.pack('>HHf',1,0,1.01)),
    (52551,7,8,struct.pack('>HHf',1,0,float('nan'))),
    (52551,7,8,struct.pack('>HHf',1,0,float('-inf'))),
    (52551,7,8,struct.pack('<HHf',1,0,1.)),  # no guessing a reversed payload
    (52551,1,8,b'\x00\x01\x00\x00\x3f\x80\x00\x00'),
    (52551,7,7,b'\x00\x01\x00\x00\x3f\x80\x00'),
])
def test_dcp_unsupported_dynamic_range_rejected(extra):
    with pytest.raises(ValueError,match='DCP|HDR'):load_profile_bytes(tone_fixture(extras=[extra]),'dcp')


def test_dcp_complete_unapplied_tag_inventory():
    extra=[(x,7,1,b'\0') for x in [52543,52544,52526,52528,52531,65000]]
    p=load_profile_bytes(tone_fixture(extras=extra),'dcp')
    assert p.metadata['ignored_processing_tags']==[52543,52544]
    assert p.metadata['ignored_calibration_tags']==[52531]
    assert p.metadata['unknown_tag_ids']==[65000]
    assert p.metadata['unapplied_tag_ids']==[52526,52528,52531,52543,52544,65000]
    assert p.metadata['observed_tag_ids']==[50940,52526,52528,52531,52543,52544,65000]
    assert p.metadata['applied_tag_ids']==[50940]
    assert p.metadata['dynamic_range']['present'] is False


@pytest.mark.parametrize('points',[(0,0,.5,.4,.5,.6,1,1),(0,0,.5,float('nan'),1,1),(0,0,.1,.9,1,1),(0,.1,1,1),(0,0,.7,.8,1,.6)])
def test_dcp_bad_tone_curves_rejected(points):
    with pytest.raises(ValueError):load_profile_bytes(tone_fixture(points),'dcp')


def test_dcp_ifd_and_table_corruption_rejected():
    good=tone_fixture()
    malformed=[good[:7],b'ZZ'+good[2:],good[:2]+struct.pack('<H',43)+good[4:],good[:-1]]
    b=bytearray(good);struct.pack_into('<I',b,22,8);malformed.append(bytes(b))
    b=bytearray(good);struct.pack_into('<I',b,18,8);malformed.append(bytes(b))
    malformed.append(dcp_bytes([(50940,11,4,struct.pack('<4f',0,0,1,1))]*2))
    malformed.append(dcp_bytes([(50981,4,3,struct.pack('<3I',1,2,1))]))
    malformed.append(dcp_bytes([(50981,4,3,struct.pack('<3I',1,2,1)),(50982,11,6,struct.pack('<6f',0,1,2,0,1,1))]))
    for raw in malformed:
        with pytest.raises(ValueError):load_profile_bytes(raw,'dcp')


def test_explicit_colour_space_golden_values():
    np.testing.assert_allclose(convert_space([[.18]*3],'linear-srgb','srgb'),[[.46135612950044164]*3],atol=1e-13)
    np.testing.assert_allclose(convert_space([[.18]*3],'linear-srgb','slog3-sgamut3cine'),[[420/1023]*3],atol=1e-12)
    np.testing.assert_allclose(convert_space([[0]*3],'linear-srgb','slog3-sgamut3'),[[95/1023]*3],atol=1e-12)
    np.testing.assert_allclose(convert_space([[.18]*3],'linear-srgb','rec709'),[[.4090077288641504]*3],atol=1e-12)


def test_bad_spaces_and_dcp_space_override_rejected():
    p=load_profile_bytes(tone_fixture(),'dcp')
    for kwargs in [{'input_space':'guess'},{'input_space':'rec709'},{'output_space':'rec709'}]:
        with pytest.raises(ValueError):convert_file(p,**kwargs)


def test_identity_compilation_is_exact_and_deterministic():
    p=load_profile_bytes(cube3(),'cube')
    a,b=convert_file(p),convert_file(p)
    assert a.table==b.table==bytes(1215)
    assert a.report==b.report
    assert a.report['metrics']['rgb_mae']==0
    assert a.report['fit']['counts']['test_total']==4361
    assert a.report['actual_camera_accuracy_verified'] is False


def test_cancel_before_read_and_during_fit():
    with pytest.raises(ConversionCancelled):convert_file('/not/opened.cube',cancelled=lambda:True)
    p=load_profile_bytes(cube3(lambda x:x*.9),'cube')
    stop=[False]
    def progress(fraction,message):
        if fraction>=.3:stop[0]=True
    with pytest.raises(ConversionCancelled):convert_file(p,progress=progress,cancelled=lambda:stop[0])


def test_preview_uses_planar_signed_coefficients_and_shape():
    coefficients=np.tile([12,-3,2],(405,1));raw=encode(coefficients)
    assert raw[:405]==bytes([12])*405 and raw[405:810]==bytes([253])*405
    source=np.full((2,3,3),.5);actual=preview_table(source,raw)
    expected=.5+np.array([12,-3,2])@model()[0]/256
    np.testing.assert_allclose(actual,np.broadcast_to(expected,(2,3,3)),atol=1e-14)
    with pytest.raises(ValueError):preview_table(source,bytes([64])*1215)
    with pytest.raises(ValueError):preview_table(np.full((2,3),np.nan),raw)


def test_nonzero_affine_fit_and_actual_bin_roundtrip():
    delta=np.array([8,-2,3])@model()[0]/256
    profile=load_profile_bytes(cube3(lambda x:x+delta),'cube','owned-affine-fixture.cube')
    result=convert_file(profile)
    assert len(result.table)==1215 and any(result.table)
    assert result.report['metrics']['rgb_mae']<.004
    assert result.report['metrics']['rgb_mae']<result.report['no_effect_baseline']['rgb_mae']*.3
    a7cr6.table_decode(result.table)
    root=Path(__file__).resolve().parents[1]
    # The bundled asset is byte-identical to the published 2.51 companion BIN;
    # using it keeps this actual-format test reproducible from the source ZIP.
    original=a7cr6.A7CR6.load(root/'bin_studio/assets/default-A7CR6.BIN')
    slots=original.to_slots();slots[0]['table']=result.table
    encoded=a7cr6.build(slots,format_version=7);parsed=a7cr6.A7CR6.parse(encoded)
    assert len(encoded)==136026 and parsed.tables[0][0]==result.table
    assert [x[0] for x in parsed.tables[1:]]==[x[0] for x in original.tables[1:]]
    assert a7cr6.build(parsed.to_slots(),format_version=7)==encoded
    json.dumps(result.report,allow_nan=False)


def test_compile_alias_does_not_double_apply_project_strength():
    p=load_profile_bytes(cube3(),'cube')
    with pytest.raises(ValueError,match='100%'):compile_profile(p,strength=.5)

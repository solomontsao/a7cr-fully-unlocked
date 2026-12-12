"""Local DCP/CUBE -> A7CR signed-7 look-table conversion.

No camera, driver, firmware, or removable-media access. A returned table is a
format-valid model approximation; it is not evidence of measured camera colour.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import hashlib,stat
import numpy as np
from .color import SPACE_CHOICES,convert_space,rows,validate_space
from .cube import CubeProfile
from .dcp import DcpProfile
from .fit import ConversionCancelled,check_cancel,decode,fit_reference,predict

MAX_SOURCE_BYTES=64*1024*1024
SPACE_OPTIONS=SPACE_CHOICES

@dataclass(frozen=True)
class SourceProfile:
    kind:str
    metadata:dict
    renderer:object

@dataclass(frozen=True)
class ConversionResult:
    table:bytes
    report:dict
    source:dict


def load_profile_bytes(raw:bytes,kind:str,filename:str='profile',*,cancelled=None)->SourceProfile:
    check_cancel(cancelled)
    if not isinstance(raw,bytes) or not 1<=len(raw)<=MAX_SOURCE_BYTES:raise ValueError('Source must contain 1..64 MiB of profile data')
    kind=kind.lower().lstrip('.')
    if kind not in ('cube','dcp'):raise ValueError('Select a .cube or .dcp source')
    renderer=CubeProfile(raw,cancelled=cancelled) if kind=='cube' else DcpProfile(raw)
    check_cancel(cancelled)
    source={'kind':kind,'filename':Path(filename).name,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),**renderer.metadata}
    return SourceProfile(kind,source,renderer)


def load_profile(path,*,cancelled=None)->SourceProfile:
    check_cancel(cancelled);p=Path(path)
    kind=p.suffix.lower().lstrip('.')
    if kind not in ('cube','dcp'):raise ValueError('Select a .cube or .dcp source')
    info=p.stat()
    if not stat.S_ISREG(info.st_mode):raise ValueError('Profile input must be a regular local file')
    if not 1<=info.st_size<=MAX_SOURCE_BYTES:raise ValueError('Profile input exceeds the 64 MiB bound or is empty')
    with p.open('rb') as stream:raw=stream.read(MAX_SOURCE_BYTES+1)
    if len(raw)!=info.st_size:raise ValueError('Profile file changed while reading; retry with a stable local copy')
    return load_profile_bytes(raw,kind,p.name,cancelled=cancelled)


def inspect_profile(path)->dict:
    return dict(load_profile(path).metadata)


def _samples(rgb):
    a=np.asarray(rgb,dtype=np.float64)
    if a.ndim<2 or a.shape[-1]!=3 or not np.isfinite(a).all() or np.any((a<0)|(a>1)):
        raise ValueError('Expected finite RGB samples/image with final dimension 3 in 0..1')
    return a,a.reshape(-1,3)


def apply_source_to_rgb(profile_or_path,rgb,*,input_space='srgb',output_space='srgb',strength=1.0,clip=True):
    profile=profile_or_path if isinstance(profile_or_path,SourceProfile) else load_profile(profile_or_path)
    original,source=_samples(rgb)
    if not np.isfinite(strength) or not 0<=strength<=1:raise ValueError('Reference strength must be in 0..1')
    validate_space(input_space);validate_space(output_space)
    if profile.kind=='dcp':
        if input_space!='srgb' or output_space!='srgb':raise ValueError('DCP look extraction uses its fixed ProPhoto/sRGB reference; CUBE spaces do not apply')
        transformed=profile.renderer.sample(source)
    else:
        entering=convert_space(source,'srgb',input_space)
        transformed=convert_space(profile.renderer.sample(entering),output_space,'srgb')
    if not np.isfinite(transformed).all():raise ValueError('Profile reference produced nonfinite colours')
    transformed=source+float(strength)*(transformed-source)
    if clip:transformed=np.clip(transformed,0,1)
    return transformed.reshape(original.shape)


def preview_table(rgb,table:bytes):
    original,source=_samples(rgb)
    coefficients=decode(table)
    # Keep previews bounded in memory for user photos; the GUI also limits size.
    output=np.empty_like(source)
    for first in range(0,len(source),65536):
        output[first:first+65536]=predict(source[first:first+65536],coefficients)
    return output.reshape(original.shape)


def simulate_table(table:bytes,rgb):
    return preview_table(rgb,table)


def _source_warnings(profile):
    if profile.kind != 'dcp': return []
    source = profile.metadata
    warnings = ['DCP 仅提取 LookTable 和 ProfileToneCurve 外观；未移植传感器矩阵、HueSat 校准或完整 Adobe RAW 流程。']
    if source['ignored_processing_tags']: warnings.append('该 DCP 含未应用的处理标签（如曝光、黑位、RGB 表或增益），详见来源清单。')
    if source['unknown_tag_ids']: warnings.append('该 DCP 含本工具不识别且未应用的标签，完整编号见来源清单。')
    if source['encoding_ignored_for_2_5d']: warnings.append('按 DNG 规范，2.5D LookTable 不使用数值轴编码标签。')
    return warnings


def convert_file(path_or_profile,*,input_space='srgb',output_space='srgb',progress=None,cancelled=None,
                 mode='residual',calibration_input=None)->ConversionResult:
    if mode not in ('residual', 'native'):
        raise ValueError('Unknown conversion mode')
    if mode == 'native':
        from .native_model import require_native_model
        require_native_model(calibration_input)
    if calibration_input is not None:
        raise ValueError('Calibration input is for native-model intake, not the existing residual proxy')
    check_cancel(cancelled)
    if progress:progress(0.,'读取并检查滤镜文件')
    profile=path_or_profile if isinstance(path_or_profile,SourceProfile) else load_profile(path_or_profile,cancelled=cancelled)
    validate_space(input_space);validate_space(output_space)
    if profile.kind=='dcp' and (input_space!='srgb' or output_space!='srgb'):raise ValueError('DCP does not use CUBE input/output-space choices')
    def render(rgb):return apply_source_to_rgb(profile,rgb,input_space=input_space,output_space=output_space,clip=False)
    raw,report=fit_reference(render,progress=progress,cancelled=cancelled)
    source=dict(profile.metadata)
    report.update(schema='a7cr-bin-studio-conversion/1',source=source,strength=1.0,
                  input_space=input_space,output_space=output_space,
                  strength_scope='Fit and metrics are at 100%; project strength scales the stored signed coefficients without refitting')
    report['warnings'].extend(_source_warnings(profile))
    if progress:progress(1.,'已生成色表；真机色彩仍需验收')
    check_cancel(cancelled)
    return ConversionResult(raw,report,source)


def compile_profile(path_or_profile,*,strength=1.0,input_space='srgb',output_space='srgb',cancel_check=None,progress=None)->ConversionResult:
    if strength!=1.0:raise ValueError('Compile at 100%; change project strength by scaling the stored signed coefficients')
    return convert_file(path_or_profile,input_space=input_space,output_space=output_space,cancelled=cancel_check,progress=progress)


def convert_with_native_model(path_or_profile,model,initial_recipe,controls,*,
                              input_space='srgb',output_space='srgb',**fit_options):
    """Developer adapter for real joint optimization with a bound renderer.

    No renderer is currently approved for production A7CR fitting. The
    optimizer independently rejects foreign/unregistered model identities;
    its explicit synthetic test route returns a non-exportable result.
    """
    from .joint_fit import fit_native_reference
    cancelled=fit_options.get('cancelled')
    profile=path_or_profile if isinstance(path_or_profile,SourceProfile) else load_profile(path_or_profile,cancelled=cancelled)
    validate_space(input_space);validate_space(output_space)
    if profile.kind=='dcp' and (input_space!='srgb' or output_space!='srgb'):
        raise ValueError('DCP does not use CUBE input/output-space choices')
    def reference(rgb):
        return apply_source_to_rgb(profile,rgb,input_space=input_space,output_space=output_space,clip=False)
    result=fit_native_reference(reference,model,initial_recipe,controls,source=dict(profile.metadata),**fit_options)
    result.report.update(source=dict(profile.metadata),input_space=input_space,output_space=output_space,
                         target_scope='DCP LookTable/ProfileToneCurve only; not full RAW rendering' if profile.kind == 'dcp'
                                      else 'CUBE in its explicitly selected input/output spaces; normalized sRGB comparison')
    result.report['warnings'].extend(_source_warnings(profile))
    return result

__all__=['ConversionResult','SourceProfile','ConversionCancelled','SPACE_CHOICES','SPACE_OPTIONS',
         'load_profile','load_profile_bytes','inspect_profile','convert_file','compile_profile',
         'apply_source_to_rgb','preview_table','simulate_table','convert_with_native_model']

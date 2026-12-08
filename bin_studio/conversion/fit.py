"""Bounded grid-only fit using the project's already documented proxy model.

Adapted from QAQLeonard/a7c2-tools af4228d looktool/native.py (MIT). The 5x9x9
packing is a binary contract; BT.601 coordinates and the C2 response are
provisional hypotheses, never labelled A7CR colour calibration.
"""
from functools import lru_cache
from pathlib import Path
import hashlib,itertools,json
import numpy as np
from .color import rows

MODEL_SCOPE='既有研究的 BT.601 坐标假设与 A7C II 历史响应近似；仅拟合 1215 字节网格，不含原生矩阵/CC1/Gamma，也不是 A7CR 实测色彩标定。'

class ConversionCancelled(RuntimeError):
    pass


def check_cancel(cancelled):
    if cancelled is not None and cancelled():raise ConversionCancelled('Conversion cancelled')


@lru_cache(maxsize=1)
def model():
    path=Path(__file__).parent/'assets'/'rendering-model-v1.json';raw=path.read_bytes();data=json.loads(raw)
    if data.get('schema')!='a7c2-look-calibration/1' or data.get('coordinate_model')!='bt601-limited-provisional':raise ValueError('Unexpected bundled response model')
    response=np.asarray(data['response_matrix'],dtype=float)
    if response.shape!=(3,3) or not np.isfinite(response).all() or np.linalg.cond(response)>30:raise ValueError('Invalid bundled response matrix')
    response.setflags(write=False)
    return response,hashlib.sha256(raw).hexdigest()


def interpolation(source):
    a=rows(source)
    if np.any((a<0)|(a>1)):raise ValueError('Reference RGB must be in 0..1')
    kr,kb=.299,.114;kg=1-kr-kb
    matrix=np.array([[kr,kg,kb],[-kr/(2*(1-kb)),-kg/(2*(1-kb)),.5],[.5,-kg/(2*(1-kr)),-kb/(2*(1-kr))]])
    coordinate=(a@matrix.T-[16/255,0,0])*255/np.array([219,224,224])
    at=np.clip(coordinate*[4,8,8]+[0,4,4],[0,0,0],[4,8,8]);lo=np.minimum(at.astype(int),[3,7,7]);fraction=at-lo
    ids=[];weights=[]
    for dy,dc1,dc2 in itertools.product((0,1),repeat=3):
        ids.append((lo[:,0]+dy)*81+(lo[:,1]+dc1)*9+lo[:,2]+dc2)
        weights.append(np.prod(np.where([dy,dc1,dc2],fraction,1-fraction),axis=1))
    return np.stack(ids,axis=1),np.stack(weights,axis=1)


def encode(coefficients):
    a=np.asarray(coefficients)
    if a.shape!=(405,3) or not np.isfinite(a).all() or np.any(a!=np.rint(a)) or np.any((a < -64)|(a>63)):
        raise ValueError('Expected 405x3 signed-7 integer coefficients')
    return a.astype('i1').T.copy().tobytes()


def decode(raw):
    if not isinstance(raw,(bytes,bytearray)) or len(raw)!=1215:raise ValueError('Expected a 1215-byte signed-7 table')
    a=np.frombuffer(raw,dtype='i1').reshape(3,405).T.astype(int)
    encode(a)
    return a


def predict(source,coefficients):
    ids,weights=interpolation(source)
    delta=np.sum(np.asarray(coefficients)[ids]*weights[:,:,None],axis=1)/256
    return np.clip(rows(source)+delta@model()[0],0,1)


@lru_cache(maxsize=1)
def smoothness():
    h=np.zeros((405,405))
    for y,c1,c2 in itertools.product(range(5),range(9),range(9)):
        i=y*81+c1*9+c2
        for exists,j in ((y<4,i+81),(c1<8,i+9),(c2<8,i+1)):
            if exists:h[i,i]+=1;h[j,j]+=1;h[i,j]-=1;h[j,i]-=1
    h.setflags(write=False)
    return h


def equations(source,target,cancelled):
    ids,weights=interpolation(source);delta=(target-source)@np.linalg.inv(model()[0])*256
    h,rhs=np.zeros((405,405)),np.zeros((405,3))
    for i in range(8):
        check_cancel(cancelled)
        np.add.at(rhs,ids[:,i],weights[:,i,None]*delta)
        for j in range(8):np.add.at(h,(ids[:,i],ids[:,j]),weights[:,i]*weights[:,j])
    return h,rhs


def constrained_fit(h,rhs,smooth,cancelled,step):
    a=h+smooth*smoothness()+np.eye(405)*.001
    x=np.clip(np.linalg.solve(a,rhs),-64,63);residual=rhs-a@x;update=float('inf')
    for epoch in range(300):
        check_cancel(cancelled);update=0.
        for i in range(405):
            dx=np.clip(x[i]+residual[i]/a[i,i],-64,63)-x[i]
            update=max(update,float(np.max(np.abs(dx))));x[i]+=dx;residual-=a[:,i,None]*dx[None,:]
        if epoch%8==0:step(epoch)
        if update<.0001:break
    return np.rint(x).astype(int),{'epochs':epoch+1,'max_coordinate_update':update,'converged':bool(update<.0001)}


def metrics(actual,expected):
    e=np.abs(rows(actual)-rows(expected));mae=float(e.mean());p95=float(np.quantile(e,.95));maximum=float(e.max())
    return {'rgb_mae':mae,'rgb_rmse':float(np.sqrt(np.mean(e*e))),'p95_abs_rgb':p95,'max_abs_rgb':maximum,
            'rgb_mae_8bit':mae*255,'p95_abs_rgb_8bit':p95*255,'max_abs_rgb_8bit':maximum*255}


def fit_reference(render,*,progress=None,cancelled=None):
    def emit(fraction,message):
        check_cancel(cancelled)
        if progress:progress(float(fraction),message)
    emit(.1,'准备独立训练、选择与验证颜色')
    rng=np.random.default_rng(251100)
    gray=np.repeat(np.linspace(.01,.99,512)[:,None],3,axis=1)
    training=np.r_[rng.uniform(.015,.985,(12000,3)),np.tile(gray,(4,1))]
    validation=rng.uniform(.015,.985,(2048,3))
    testing=np.r_[rng.uniform(.015,.985,(4096,3)),np.repeat(np.linspace(0,1,257)[:,None],3,axis=1),np.array(list(itertools.product((0.,1.),repeat=3)))]
    def reference(a):
        raw=rows(render(a))
        if raw.shape!=a.shape:raise ValueError('Reference renderer returned the wrong shape')
        return np.clip(raw,0,1)
    target=reference(training);emit(.2,'建立网格约束方程')
    selection_target=reference(validation)
    if np.max(np.abs(target-training))<1e-12 and np.max(np.abs(selection_target-validation))<1e-12:
        coefficients=np.zeros((405,3),dtype=int);convergence={'epochs':0,'max_coordinate_update':0.,'converged':True};smooth=0.;trials=[]
        emit(.85,'参考变换为恒等，使用零修正网格')
    else:
        h,rhs=equations(training,target,cancelled);trials=[]
        for i,smooth in enumerate((.1,1.,10.)):
            emit(.3+i*.17,f'拟合网格 {i+1}/3')
            c,conv=constrained_fit(h,rhs,smooth,cancelled,lambda epoch:emit(.3+i*.17+min(epoch/300,.99)*.16,f'拟合网格 {i+1}/3，迭代 {epoch+1}'))
            score=metrics(predict(validation,c),selection_target)
            trials.append((score['rgb_mae'],smooth,c,conv,score))
        _,smooth,coefficients,convergence,_=min(trials,key=lambda t:t[0])
    emit(.87,'验证量化后的实际 1215 字节网格')
    raw=encode(coefficients);coefficients=decode(raw)
    unbounded=rows(render(testing));expected=np.clip(unbounded,0,1);actual=predict(testing,coefficients)
    m=metrics(actual,expected);baseline=metrics(testing,expected)
    clipped=int(np.count_nonzero((unbounded<0)|(unbounded>1)))
    saturated=int(np.count_nonzero((coefficients==-64)|(coefficients==63)))
    quality={'coefficient_min':int(coefficients.min()),'coefficient_max':int(coefficients.max()),
        'saturated_coefficients':saturated,'saturated_fraction':saturated/1215,
        'target_clipped_components':clipped,'target_components':int(unbounded.size),'clipped_fraction':clipped/unbounded.size,
        'clipping_scope':'Final reference RGB only; DCP internal clamps are part of its renderer'}
    warnings=[MODEL_SCOPE]
    if not convergence['converged']:warnings.append('约束拟合达到迭代上限；已保留结果和误差，请检查预览。')
    if m['rgb_mae_8bit']>6 or m['p95_abs_rgb_8bit']>20:warnings.append('该外观超出小型机内网格的准确表达能力；模型色差较大。')
    if saturated/1215>.05:warnings.append('较多系数触及 -64/63 边界；可降低项目中的滤镜强度。')
    if clipped:warnings.append('参考输出存在超出 sRGB 0..1 的分量，拟合目标已裁切。')
    if m['rgb_mae']>baseline['rgb_mae']+1e-9:warnings.append('独立验证上的误差高于零修正基线，请谨慎判断该拟合是否有用。')
    report={'metrics':m,'no_effect_baseline':baseline,'quality':quality,'warnings':warnings,
        'model_scope':MODEL_SCOPE,'model_sha256':model()[1],
        'model_source_commit':'af4228d38fb7aa0577d13b38fd986622dff9f009',
        'actual_camera_accuracy_verified':False,'metrics_scope':'Quantized table at 100% strength; synthetic holdout; excludes response-model error',
        'fit':{'converged':convergence['converged'],'epochs':convergence['epochs'],
            'max_coordinate_update':convergence['max_coordinate_update'],'selected_smoothness':smooth,
            'seed':251100,'counts':{'train':len(training),'selection':len(validation),'test_random':4096,'test_gray':257,'test_boundary':8,'test_total':len(testing)},
            'selection_trials':[{'smoothness':t[1],'metrics':t[4],'convergence':t[3]} for t in trials]},
        'table_sha256':hashlib.sha256(raw).hexdigest(),'table_bytes':1215,'camera_io':False}
    emit(.98,'转换与独立验证完成')
    return raw,report

"""Read-only MGU21 profile API; no native flash or environment mutation."""
from pathlib import Path
from functools import lru_cache
from . import mgu21_profile_generator as generator

@lru_cache(maxsize=1)
def catalog():
    return generator.load_catalog(Path(__file__).with_name('mgu21_profile_catalog.json'))

def handle(env, method, action, body, root):
    if env.get('kind') != 'mgu21':
        raise ValueError('MGU21 environment required')
    if method == 'GET' and action == 'catalog':
        c = catalog()
        return {'parameters': c['parameters'], 'hmi_sha256': c['hmi_sha256'], 'native_applied': False}
    if method != 'POST' or action != 'preview':
        raise ValueError('Use GET catalog or POST preview')
    if not isinstance(body, dict): raise ValueError('JSON object required')
    allowed = {'reference','use_env_vin','vin','type_key','production_month','sa','fa_complete','touch_hardware'}
    if set(body)-allowed: raise ValueError('Unknown preview field')
    for key in ('reference','use_env_vin','fa_complete'):
        if key in body and type(body[key]) is not bool: raise ValueError(key+' must be boolean')
    for key in ('vin','type_key','production_month','touch_hardware'):
        if key in body and (not isinstance(body[key],str) or len(body[key])>32): raise ValueError('Invalid '+key)
    sa=body.get('sa',[])
    if not isinstance(sa,list) or len(sa)>300 or any(not isinstance(x,str) or len(x)>8 for x in sa): raise ValueError('Invalid SA list')
    v=body.get('vin') or None
    if body.get('use_env_vin'):
        if v: raise ValueError('Choose explicit or saved VIN, not both')
        v=(env.get('coding') or {}).get('vin')
        if not v: raise ValueError('No VIN saved in this environment')
    return generator.build_profile(catalog(), vin=v, type_key=body.get('type_key') or None,
        production_month=body.get('production_month') or None, sa=sa, fa_complete=body.get('fa_complete',False),
        touch_hardware=body.get('touch_hardware','unknown'), fixture=body.get('reference',False),
        kis_cache=Path(root)/'cache/vin_types.json')

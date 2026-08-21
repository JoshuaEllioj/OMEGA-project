from __future__ import annotations
from .ir import SkillCapsule, Node, IRValidationError

def _schema_compatible(out_schema,in_schema):
    ot=out_schema.get('type');it=in_schema.get('type')
    return not ot or not it or ot==it or (ot=='integer' and it=='number')

def compose_skills(skill_id,version,a:SkillCapsule,b:SkillCapsule,mapping:dict):
    # mapping: b_input -> a_output key. Unmapped B inputs become composition inputs.
    for bi,ao in mapping.items():
        if ao not in a.outputs or bi not in b.inputs:raise IRValidationError(f'bad mapping {ao}->{bi}')
        if not _schema_compatible(a.outputs[ao],b.inputs[bi]):raise IRValidationError(f'incompatible {ao}->{bi}')
    comp_inputs=dict(a.inputs)
    for k,s in b.inputs.items():
        if k not in mapping:comp_inputs.setdefault(k,s)
    n1=Node('call_a','CALL_SKILL',skill_id=a.id,args={k:{'$input':k} for k in a.inputs})
    bargs={}
    for k in b.inputs:
        if k in mapping:bargs[k]={'$node':{'id':'call_a','path':'emitted.'+mapping[k]}}
        else:bargs[k]={'$input':k}
    n2=Node('call_b','CALL_SKILL',skill_id=b.id,args=bargs)
    n3=Node('emit_result','EMIT',args={key:{'$node':{'id':'call_b','path':'emitted.'+key}} for key in b.outputs})
    perms=sorted(set(a.permissions)|set(b.permissions))
    return SkillCapsule(id=skill_id,version=version,description=f'{a.id} -> {b.id}',inputs=comp_inputs,outputs=b.outputs,nodes=[n1,n2,n3],permissions=perms,dependencies=[{'skill_id':a.id,'version':a.version},{'skill_id':b.id,'version':b.version}],provenance={'composition':'typed','mapping':mapping},tags=sorted(set(a.tags+b.tags)))

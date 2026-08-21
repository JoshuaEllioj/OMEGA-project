from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional
import json, hashlib

NODE_KINDS={"TOOL_CALL","TRANSFORM","ASSERT","BRANCH","LOOP","PARALLEL","WAIT","EMIT","CALL_SKILL","REQUEST_CONFIRMATION","FAIL"}

@dataclass
class Node:
    node_id:str
    kind:str
    tool:Optional[str]=None
    args:Dict[str,Any]=field(default_factory=dict)
    bind:Dict[str,str]=field(default_factory=dict)
    condition:Any=None
    body:List[Dict[str,Any]]=field(default_factory=list)
    else_body:List[Dict[str,Any]]=field(default_factory=list)
    iterable:Any=None
    item_var:Optional[str]=None
    skill_id:Optional[str]=None
    meta:Dict[str,Any]=field(default_factory=dict)

@dataclass
class SkillCapsule:
    id:str
    version:int
    description:str=""
    inputs:Dict[str,Any]=field(default_factory=dict)
    outputs:Dict[str,Any]=field(default_factory=dict)
    triggers:List[Dict[str,Any]]=field(default_factory=list)
    preconditions:List[Any]=field(default_factory=list)
    nodes:List[Node]=field(default_factory=list)
    edges:List[Dict[str,Any]]=field(default_factory=list)
    postconditions:List[Any]=field(default_factory=list)
    rollback:Dict[str,Any]=field(default_factory=lambda:{"policy":"ON_FAILURE"})
    permissions:List[str]=field(default_factory=list)
    dependencies:List[Dict[str,Any]]=field(default_factory=list)
    assumptions:List[Dict[str,Any]]=field(default_factory=list)
    reality_contract:Dict[str,Any]=field(default_factory=dict)
    composition:Dict[str,Any]=field(default_factory=dict)
    provenance:Dict[str,Any]=field(default_factory=dict)
    tests:List[Dict[str,Any]]=field(default_factory=list)
    reliability:Dict[str,Any]=field(default_factory=lambda:{"successes":0,"failures":0,"score":0.0})
    cost_profile:Dict[str,Any]=field(default_factory=dict)
    portability:Dict[str,Any]=field(default_factory=lambda:{"mode":"PORTABLE"})
    private_bindings:Dict[str,Any]=field(default_factory=dict)
    status:str="candidate"
    tags:List[str]=field(default_factory=list)

    def to_dict(self, portable:bool=False)->Dict[str,Any]:
        d=asdict(self)
        if portable:
            d.pop("private_bindings",None)
        return d
    def to_json(self,portable:bool=False)->str:
        return json.dumps(self.to_dict(portable),indent=2,sort_keys=True,ensure_ascii=False)
    def digest(self)->str:
        return hashlib.sha256(self.to_json(portable=True).encode()).hexdigest()
    @classmethod
    def from_dict(cls,d:Dict[str,Any])->"SkillCapsule":
        x=dict(d);x["nodes"]=[n if isinstance(n,Node) else Node(**n) for n in x.get("nodes",[])]
        return cls(**x)

class IRValidationError(ValueError): pass

def _type_name(v):
    if isinstance(v,bool):return "boolean"
    if isinstance(v,int) and not isinstance(v,bool):return "integer"
    if isinstance(v,float):return "number"
    if isinstance(v,str):return "string"
    if isinstance(v,list):return "array"
    if isinstance(v,dict):return "object"
    if v is None:return "null"
    return type(v).__name__

def validate_value_against_schema(value,schema,path="value"):
    if not schema:return
    t=schema.get("type") if isinstance(schema,dict) else None
    if t:
        allowed=t if isinstance(t,list) else [t]
        actual=_type_name(value)
        if actual not in allowed and not (actual=="integer" and "number" in allowed):
            raise IRValidationError(f"{path}: expected {allowed}, got {actual}")
    if isinstance(value,dict) and isinstance(schema,dict):
        for k in schema.get("required",[]):
            if k not in value: raise IRValidationError(f"{path}: missing {k}")

def validate_capsule(skill:SkillCapsule, tool_contracts:Optional[Dict[str,Any]]=None)->bool:
    if not skill.id or skill.version<1: raise IRValidationError("invalid id/version")
    ids=set()
    for n in skill.nodes:
        if n.node_id in ids: raise IRValidationError(f"duplicate node {n.node_id}")
        ids.add(n.node_id)
        if n.kind not in NODE_KINDS: raise IRValidationError(f"unsupported node kind {n.kind}")
        if n.kind=="TOOL_CALL":
            if not n.tool: raise IRValidationError(f"{n.node_id}: missing tool")
            if tool_contracts is not None and n.tool not in tool_contracts:
                raise IRValidationError(f"{n.node_id}: unknown tool {n.tool}")
        if n.kind=="LOOP" and (n.iterable is None or not n.item_var): raise IRValidationError("loop missing iterable/item_var")
        if n.kind=="CALL_SKILL" and not n.skill_id: raise IRValidationError("call_skill missing skill_id")
    return True

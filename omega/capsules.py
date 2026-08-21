from __future__ import annotations
from pathlib import Path
import json,zipfile,tempfile,copy
from .ir import SkillCapsule,validate_capsule

def export_capsule(skill:SkillCapsule,out_path,mode="PORTABLE",team_bindings=None):
    out=Path(out_path);out.parent.mkdir(parents=True,exist_ok=True)
    portable=skill.to_dict(portable=True)
    required={k:{"type":"string"} for k in skill.private_bindings}
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps({k:portable[k] for k in ["id","version","description","inputs","outputs","permissions","dependencies","provenance","portability"]},indent=2))
        z.writestr("graph.json",json.dumps({"nodes":portable["nodes"],"edges":portable["edges"],"preconditions":portable["preconditions"],"postconditions":portable["postconditions"],"rollback":portable["rollback"]},indent=2))
        z.writestr("tests/tests.json",json.dumps(portable.get("tests",[]),indent=2))
        z.writestr("portable_defaults.json",json.dumps({},indent=2))
        z.writestr("required_binding_schema.json",json.dumps(required,indent=2))
        z.writestr("capsule.json",json.dumps(portable,indent=2))
        if mode=="TEAM" and team_bindings:z.writestr("team_bindings.json",json.dumps(team_bindings,indent=2))
        if mode=="PRIVATE_LOCAL":z.writestr("private_binding/private.json",json.dumps(skill.private_bindings,indent=2))
    return out

def import_capsule(path,bindings=None):
    with zipfile.ZipFile(path) as z:d=json.loads(z.read("capsule.json"));required=json.loads(z.read("required_binding_schema.json"))
    missing=set(required)-set((bindings or {}))
    if missing:raise ValueError(f"missing private bindings: {sorted(missing)}")
    s=SkillCapsule.from_dict(d);s.private_bindings=copy.deepcopy(bindings or {});validate_capsule(s);return s

def scan_portable_for_private_values(path,private_values):
    hits=[]
    with zipfile.ZipFile(path) as z:
        blobs=[z.read(n) for n in z.namelist()]
    for v in private_values:
        b=str(v).encode()
        if any(b in blob for blob in blobs):hits.append(str(v))
    return hits

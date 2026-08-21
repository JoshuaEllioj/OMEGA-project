from __future__ import annotations
from pathlib import Path
from typing import Optional,Set
import json,time,copy
from .ir import SkillCapsule

VALID={"candidate","tested","verified","active","stale","deprecated"}
class SkillRegistry:
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True);(self.root/"bodies").mkdir(exist_ok=True)
        self.manifest_path=self.root/"manifests.json";self.manifests={};self.active={};self._load()
    def _key(self,sid,v):return f"{sid}@{v}"
    def _load(self):
        if self.manifest_path.exists():
            d=json.loads(self.manifest_path.read_text());self.manifests=d.get("manifests",{});self.active=d.get("active",{})
    def _save(self):self.manifest_path.write_text(json.dumps({"manifests":self.manifests,"active":self.active},indent=2,sort_keys=True),encoding="utf-8")
    def add(self,skill:SkillCapsule,status="candidate"):
        if status not in VALID:raise ValueError(status)
        skill.status=status;k=self._key(skill.id,skill.version);p=self.root/"bodies"/(k.replace("/","_")+".json")
        p.write_text(skill.to_json(),encoding="utf-8")
        self.manifests[k]={"id":skill.id,"version":skill.version,"status":status,"description":skill.description,"inputs":skill.inputs,"outputs":skill.outputs,"triggers":skill.triggers,"permissions":skill.permissions,"dependencies":skill.dependencies,"assumptions":skill.assumptions,"reality_contract":skill.reality_contract,"composition":skill.composition,"portability":skill.portability,"provenance":skill.provenance,"reliability":skill.reliability,"tags":skill.tags,"tools":sorted({n.tool for n in skill.nodes if n.tool}),"body_path":str(p.relative_to(self.root)),"body_bytes":p.stat().st_size,"updated_at":time.time()}
        self._save();return skill
    def set_status(self,sid,v,status):
        if status not in VALID:raise ValueError(status)
        k=self._key(sid,v);self.manifests[k]["status"]=status
        p=self.root/self.manifests[k]["body_path"]
        if p.exists():
            body=json.loads(p.read_text(encoding="utf-8"));body["status"]=status;p.write_text(json.dumps(body,indent=2,sort_keys=True,ensure_ascii=False),encoding="utf-8")
        if status=="active":self.active[sid]=v
        self._save()
    def get(self,sid,v):
        k=self._key(sid,v);p=self.root/self.manifests[k]["body_path"];return SkillCapsule.from_dict(json.loads(p.read_text()))
    def latest(self,sid,statuses:Optional[Set[str]]=None):
        ms=[m for m in self.manifests.values() if m["id"]==sid and (not statuses or m["status"] in statuses)]
        if not ms:raise KeyError(sid)
        m=max(ms,key=lambda x:x["version"]);return self.get(sid,m["version"])
    def active_skill(self,sid):
        if sid not in self.active:return self.latest(sid,{"verified","active"})
        return self.get(sid,self.active[sid])
    def correct(self,sid,patch_fn,reason="user correction"):
        prev=self.latest(sid);d=prev.to_dict();d["version"]=prev.version+1;d["status"]="candidate";d["provenance"]={**d.get("provenance",{}),"correction":{"from":prev.version,"reason":reason}}
        nxt=SkillCapsule.from_dict(d);patch_fn(nxt);self.add(nxt,"candidate");return nxt
    def activate(self,sid,v):
        old=self.active.get(sid)
        if old is not None and self._key(sid,old) in self.manifests:self.set_status(sid,old,"verified")
        self.set_status(sid,v,"active")
        # downstream dependents become stale
        for k,m in self.manifests.items():
            if any(d.get("skill_id")==sid and not d.get("compatible",False) for d in m.get("dependencies",[])):
                m["status"]="stale"
        self._save()
    def rollback(self,sid):
        versions=sorted([m["version"] for m in self.manifests.values() if m["id"]==sid and m["status"] in {"verified","active"}],reverse=True)
        cur=self.active.get(sid)
        target=next((v for v in versions if v!=cur),None)
        if target is None:raise RuntimeError("no rollback version")
        self.activate(sid,target);return target

    def mark_tool_contract_changed(self,tool_name,new_version):
        affected=[]
        for k,m in self.manifests.items():
            if tool_name in m.get("tools",[]) and m.get("status") in {"verified","active"}:
                m["status"]="stale";m["stale_reason"]={"tool":tool_name,"new_version":new_version};affected.append(k)
        self._save();return affected
    def version_history(self,sid):
        return sorted([copy.deepcopy(m) for m in self.manifests.values() if m["id"]==sid],key=lambda x:x["version"])
    def list_manifests(self,status=None):return [copy.deepcopy(m) for m in self.manifests.values() if status is None or m["status"]==status]

from __future__ import annotations
from pathlib import Path
import json,time,uuid,copy

class EventWorld:
    SCHEMA_VERSION=1
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.events=[];self.state={"facts":{},"goals":{},"skills":{},"permissions":{},"entities":{}}
        if self.path.exists():self._load()
    def append(self,event_type,payload,source="system",supersedes=None):
        e={"id":str(uuid.uuid4()),"schema_version":self.SCHEMA_VERSION,"ts":time.time(),"type":event_type,"payload":copy.deepcopy(payload),"source":source,"supersedes":supersedes}
        with self.path.open("a",encoding="utf-8") as f:f.write(json.dumps(e,sort_keys=True)+"\n")
        self.events.append(e);self._apply(e);return e
    def _load(self):
        self.events=[];self.state={"facts":{},"goals":{},"skills":{},"permissions":{},"entities":{}}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():e=json.loads(line);self.events.append(e);self._apply(e)
    def _apply(self,e):
        t,p=e["type"],e["payload"]
        if t in {"FactAdded","FactCorrected"}:self.state["facts"][p["key"]]={"value":p["value"],"event_id":e["id"],"status":"current"}
        elif t=="GoalCreated":self.state["goals"][p["id"]]={**p,"status":p.get("status","open"),"event_id":e["id"]}
        elif t in {"GoalBlocked","GoalUnblocked","GoalCompleted"}:
            gid=p["id"];self.state["goals"].setdefault(gid,{"id":gid});self.state["goals"][gid]["status"]={"GoalBlocked":"blocked","GoalUnblocked":"open","GoalCompleted":"completed"}[t]
        elif t.startswith("Skill"):
            sid=p.get("id") or p.get("skill_id");self.state["skills"].setdefault(sid,{}).update(p);self.state["skills"][sid]["last_event"]=t
        elif t=="PermissionChanged":self.state["permissions"][p["scope"]]=p["value"]
        elif t in {"EntityAdded","EntityMerged"}:self.state["entities"][p["id"]]=p
    def correct_fact(self,key,value,source="user"):
        old=self.state["facts"].get(key,{}).get("event_id");return self.append("FactCorrected",{"key":key,"value":value},source,old)
    def query_events(self,event_type=None):return [copy.deepcopy(e) for e in self.events if event_type is None or e["type"]==event_type]
    def snapshot(self):return copy.deepcopy(self.state)

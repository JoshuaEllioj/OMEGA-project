from __future__ import annotations
from pathlib import Path
import json,time,copy

class GoalTriggerEngine:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.goals={};self.triggers=[]
        if self.path.exists():
            d=json.loads(self.path.read_text());self.goals=d.get("goals",{});self.triggers=d.get("triggers",[])
    def _save(self):self.path.write_text(json.dumps({"goals":self.goals,"triggers":self.triggers},indent=2,sort_keys=True),encoding="utf-8")
    def add_goal(self,gid,description,priority=1):self.goals[gid]={"id":gid,"description":description,"priority":priority,"status":"open"};self._save()
    def add_trigger(self,trigger_type,match,skill_id,goal_id=None,requires_confirmation=False):
        self.triggers.append({"type":trigger_type,"match":copy.deepcopy(match),"skill_id":skill_id,"goal_id":goal_id,"requires_confirmation":requires_confirmation,"enabled":True});self._save()
    def process(self,event):
        out=[]
        for tr in self.triggers:
            if not tr.get("enabled",True) or tr["type"]!=event.get("type"):continue
            if all(event.get("payload",{}).get(k)==v for k,v in tr.get("match",{}).items()):
                g=self.goals.get(tr.get("goal_id")) if tr.get("goal_id") else None
                if g and g.get("status")!="open":continue
                out.append({"skill_id":tr["skill_id"],"action":"SUGGEST" if tr.get("requires_confirmation") else "EXECUTE","goal_id":tr.get("goal_id")})
        return out

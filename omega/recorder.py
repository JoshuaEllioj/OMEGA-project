from __future__ import annotations
from pathlib import Path
from dataclasses import asdict
import json,time,uuid,copy
from .compiler import TraceExample
class ExperienceRecorder:
    def __init__(self,path):self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
    def record(self,workflow_family,trace:TraceExample,success=True,user_corrections=None):
        item={"id":str(uuid.uuid4()),"ts":time.time(),"workflow_family":workflow_family,"success":success,"trace":asdict(trace),"user_corrections":user_corrections or []}
        with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps(item,sort_keys=True)+"\n")
        return item
    def load(self,workflow_family=None,successful_only=True):
        if not self.path.exists():return []
        out=[]
        for line in self.path.read_text(encoding='utf-8').splitlines():
            if not line.strip():continue
            x=json.loads(line)
            if workflow_family is not None and x['workflow_family']!=workflow_family:continue
            if successful_only and not x['success']:continue
            out.append(x)
        return out
    def traces(self,workflow_family):return [TraceExample(**x['trace']) for x in self.load(workflow_family)]

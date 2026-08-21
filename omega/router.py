from __future__ import annotations
import time,collections,statistics
class BoundedRouter:
    def __init__(self):
        self.manifests={};self.by_trigger=collections.defaultdict(set);self.by_input=collections.defaultdict(set);self.by_tool=collections.defaultdict(set);self.by_tag=collections.defaultdict(set)
    def add_manifest(self,m):
        key=f"{m['id']}@{m['version']}";self.manifests[key]=m
        for t in m.get('triggers',[]):self.by_trigger[str(t.get('type'))].add(key)
        for i in m.get('inputs',{}):self.by_input[i].add(key)
        for t in m.get('tools',[]):self.by_tool[t].add(key)
        for tag in m.get('tags',[]):self.by_tag[tag].add(key)
    def route(self,query,limit=10):
        t0=time.perf_counter_ns();sets=[]
        if query.get('trigger_type') is not None:sets.append(self.by_trigger.get(str(query['trigger_type']),set()))
        for i in query.get('input_keys',[]):sets.append(self.by_input.get(i,set()))
        for t in query.get('tools',[]):sets.append(self.by_tool.get(t,set()))
        for tag in query.get('tags',[]):sets.append(self.by_tag.get(tag,set()))
        if sets:
            # intersect non-empty typed constraints; if over-specific gives empty, union as fallback but still bounded by ranking.
            cand=set(sets[0])
            for s in sets[1:]:cand &= set(s)
            if not cand:cand=set().union(*sets)
        else:cand=set()
        ranked=sorted(cand,key=lambda k:(-float(self.manifests[k].get('reliability',{}).get('score',0)),-float(self.manifests[k].get('updated_at',0)),k))[:limit]
        return ranked,{"candidate_count":len(cand),"returned":len(ranked),"latency_us":(time.perf_counter_ns()-t0)/1000.0,"loaded_bodies":len(ranked),"loaded_bytes":sum(int(self.manifests[k].get('body_bytes',0)) for k in ranked)}

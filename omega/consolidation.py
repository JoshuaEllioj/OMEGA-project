from __future__ import annotations
from collections import Counter,defaultdict
import json,hashlib

def expected_roi(expected_reuses,replan_cost_saved,compile_verify_cost,maintenance_cost=0.0):
    return expected_reuses*replan_cost_saved-compile_verify_cost-maintenance_cost

def should_crystallize(trace_count,expected_reuses,replan_cost_saved,compile_verify_cost,min_traces=3):
    roi=expected_roi(expected_reuses,replan_cost_saved,compile_verify_cost)
    return trace_count>=min_traces and roi>0,roi

def graph_fingerprint(nodes):
    sig=[(n.get('kind'),n.get('tool')) if isinstance(n,dict) else (n.kind,n.tool) for n in nodes]
    return hashlib.sha256(json.dumps(sig).encode()).hexdigest()[:16]

def mine_reused_subgraphs(skills,min_families=2):
    occ=defaultdict(set);example={}
    for s in skills:
        nodes=s.nodes
        for width in (2,3):
            for i in range(max(0,len(nodes)-width+1)):
                part=nodes[i:i+width];fp=graph_fingerprint(part);occ[fp].add(s.id);example[fp]=part
    return [{"fingerprint":fp,"families":sorted(fams),"uses":len(fams),"nodes":example[fp]} for fp,fams in occ.items() if len(fams)>=min_families]

def cold_skills(manifests,now_ts,age_seconds=30*86400,min_reuse=1):
    return [m for m in manifests if now_ts-m.get('updated_at',now_ts)>age_seconds and m.get('reuse_count',0)<min_reuse]

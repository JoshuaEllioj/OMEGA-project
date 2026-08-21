from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any,Dict,List,Callable,Optional,Tuple
import copy,re,collections,itertools
from .ir import SkillCapsule,Node

@dataclass
class TraceExample:
    inputs:Dict[str,Any]
    actions:List[Dict[str,Any]]
    initial_world:Dict[str,Any]=field(default_factory=dict)
    final_world:Dict[str,Any]=field(default_factory=dict)
    assertions:List[Dict[str,Any]]=field(default_factory=list)
    correction:Optional[str]=None
    costs:Dict[str,float]=field(default_factory=dict)

SENSITIVE_HINTS=("path","folder","account","contact","email","secret","token","endpoint","ledger","note_key")

def normalize_trace(t:TraceExample)->TraceExample:
    acts=[]
    for a in t.actions:
        x={"tool":a["tool"],"args":copy.deepcopy(a.get("args",{}))}
        if "output" in a:x["output"]=copy.deepcopy(a["output"])
        acts.append(x)
    return TraceExample(copy.deepcopy(t.inputs),acts,copy.deepcopy(t.initial_world),copy.deepcopy(t.final_world),copy.deepcopy(t.assertions),t.correction,copy.deepcopy(t.costs))

def _common_input_keys(inputs):
    if not inputs:return set()
    return set.intersection(*(set(x.keys()) for x in inputs))

def _template(values, inputs_list):
    if not values or not all(isinstance(v,str) for v in values):return None
    outs=[]
    for v,inp in zip(values,inputs_list):
        s=v
        for k,val in sorted(inp.items(),key=lambda kv:len(str(kv[1])),reverse=True):
            if isinstance(val,(str,int,float)) and str(val) and str(val) in s:
                s=s.replace(str(val),"${"+k+"}")
        outs.append(s)
    if len(set(outs))==1 and "${" in outs[0]:return {"$template":outs[0]}
    return None

def _private_candidate(key,values):
    if not values or not all(v==values[0] for v in values):return False
    lk=key.lower()
    return any(h in lk for h in SENSITIVE_HINTS)

def antiunify(values,inputs_list,key_hint="",private_bindings=None):
    private_bindings=private_bindings if private_bindings is not None else {}
    common=_common_input_keys(inputs_list)
    for k in common:
        if all(v==inp[k] for v,inp in zip(values,inputs_list)):
            return {"$input":k}
    if all(isinstance(v,dict) for v in values):
        keys=set.intersection(*(set(v) for v in values)) if values else set()
        return {k:antiunify([v[k] for v in values],inputs_list,k,private_bindings) for k in sorted(keys)}
    if all(isinstance(v,list) for v in values) and len({len(v) for v in values})==1:
        return [antiunify([v[i] for v in values],inputs_list,f"{key_hint}_{i}",private_bindings) for i in range(len(values[0]))]
    if all(v==values[0] for v in values):
        if _private_candidate(key_hint,values):
            bkey=re.sub(r"[^a-zA-Z0-9_]+","_",key_hint or "private")
            private_bindings[bkey]=copy.deepcopy(values[0]);return {"$binding":bkey}
        return copy.deepcopy(values[0])
    t=_template(values,inputs_list)
    if t:return t
    return {"$unresolved_examples":copy.deepcopy(values)}

def _input_schema(traces):
    out={}
    keys=set.union(*(set(t.inputs) for t in traces)) if traces else set()
    for k in sorted(keys):
        vals=[t.inputs[k] for t in traces if k in t.inputs]
        v=vals[0] if vals else None
        typ="boolean" if isinstance(v,bool) else "integer" if isinstance(v,int) else "number" if isinstance(v,float) else "array" if isinstance(v,list) else "object" if isinstance(v,dict) else "string"
        out[k]={"type":typ,"optional":len(vals)!=len(traces)}
    return out

def _infer_permissions(tools,contracts):
    p=set()
    for tool in tools:
        if tool in contracts:p.update(contracts[tool].permissions)
    return sorted(p)

def _action_signature(a):return a["tool"]

def _lcs(seq1,seq2):
    n,m=len(seq1),len(seq2);dp=[[0]*(m+1) for _ in range(n+1)]
    for i in range(n-1,-1,-1):
        for j in range(m-1,-1,-1):dp[i][j]=1+dp[i+1][j+1] if seq1[i]==seq2[j] else max(dp[i+1][j],dp[i][j+1])
    i=j=0;out=[]
    while i<n and j<m:
        if seq1[i]==seq2[j]:out.append(seq1[i]);i+=1;j+=1
        elif dp[i+1][j]>=dp[i][j+1]:i+=1
        else:j+=1
    return out

def _infer_branch_condition(traces,present_flags):
    for k in sorted(_common_input_keys([t.inputs for t in traces])):
        vals=[t.inputs[k] for t in traces]
        if all(isinstance(v,bool) for v in vals):
            if all(bool(v)==bool(f) for v,f in zip(vals,present_flags)):
                return {"op":"eq","left":{"$input":k},"right":True}
            if all((not bool(v))==bool(f) for v,f in zip(vals,present_flags)):
                return {"op":"eq","left":{"$input":k},"right":False}
        uniq=set(map(str,vals))
        if len(uniq)<=4:
            for u in uniq:
                mask=[str(v)==u for v in vals]
                if mask==list(map(bool,present_flags)):
                    return {"op":"eq","left":{"$input":k},"right":vals[mask.index(True)]}
    return None

def _match_loop(traces):
    # Detect same run-level tool pattern with one variable-length run whose count tracks a list input.
    def runs(actions):
        out=[];i=0
        while i<len(actions):
            tool=actions[i]["tool"];j=i+1
            while j<len(actions) and actions[j]["tool"]==tool:j+=1
            out.append((tool,i,j))
            i=j
        return out
    rr=[runs(t.actions) for t in traces]
    patterns=[[x[0] for x in r] for r in rr]
    if len({tuple(p) for p in patterns})!=1:return None
    for gi,tool in enumerate(patterns[0]):
        counts=[r[gi][2]-r[gi][1] for r in rr]
        if len(set(counts))<2:continue
        for key in sorted(_common_input_keys([t.inputs for t in traces])):
            if all(isinstance(t.inputs[key],list) and len(t.inputs[key])==cnt for t,cnt in zip(traces,counts)):
                prefix=rr[0][gi][1]
                suffix=len(traces[0].actions)-rr[0][gi][2]
                middles=[t.actions[r[gi][1]:r[gi][2]] for t,r in zip(traces,rr)]
                # suffix length may vary in absolute coordinates but run pattern after target is fixed; compute each later when used.
                return prefix,gi,key,middles,rr
    return None

def _generalize_loop_args(middles,traces,list_key):
    exemplar_args=[];items=[];inputs=[]
    for t,m in zip(traces,middles):
        for i,a in enumerate(m):
            exemplar_args.append(a.get("args",{}));items.append(t.inputs[list_key][i]);inputs.append(t.inputs)
    def rec(vals,path=""):
        # exact match to item or item field
        for fld in [None]+(sorted(items[0].keys()) if items and isinstance(items[0],dict) else []):
            ok=True
            for v,it in zip(vals,items):
                target=it if fld is None else it.get(fld)
                if v!=target:ok=False;break
            if ok:return {"$item":"item",**({"path":fld} if fld else {})}
        if all(isinstance(v,dict) for v in vals):
            ks=set.intersection(*(set(v) for v in vals));return {k:rec([v[k] for v in vals],k) for k in sorted(ks)}
        return antiunify(vals,inputs,path,{})
    return rec(exemplar_args)


def _leaf_paths(obj,prefix=""):
    out=[]
    if isinstance(obj,dict):
        for k,v in obj.items():out.extend(_leaf_paths(v,f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(obj,list):
        for i,v in enumerate(obj):out.extend(_leaf_paths(v,f"{prefix}.{i}" if prefix else str(i)))
    else:out.append((prefix,obj))
    return out

def generalize_with_dataflow(values,inputs_list,traces,action_index,node_ids,private_bindings,key_hint=""):
    # First recurse so dataflow can be discovered at any argument leaf.
    if values and all(isinstance(v,dict) for v in values):
        ks=set.intersection(*(set(v) for v in values))
        return {k:generalize_with_dataflow([v[k] for v in values],inputs_list,traces,action_index,node_ids,private_bindings,k) for k in sorted(ks)}
    if values and all(isinstance(v,list) for v in values) and len({len(v) for v in values})==1:
        return [generalize_with_dataflow([v[i] for v in values],inputs_list,traces,action_index,node_ids,private_bindings,f"{key_hint}_{i}") for i in range(len(values[0]))]
    # Exact producer-output binding across every demonstration.
    for prev in range(action_index):
        paths=None;ok_paths=[]
        for ti,t in enumerate(traces):
            if prev>=len(t.actions) or 'output' not in t.actions[prev]:paths=None;break
            leaves=dict(_leaf_paths(t.actions[prev]['output']))
            matched=[path for path,val in leaves.items() if val==values[ti]]
            if not matched:paths=None;break
            ok_paths.append(set(matched));paths=set(matched) if paths is None else paths & set(matched)
        if paths:
            path=sorted(paths)[0];return {"$node":{"id":node_ids.get(prev,f"n{prev}"),"path":path}}
    return antiunify(values,inputs_list,key_hint,private_bindings)

def repeated_subsequences(traces):
    counts=collections.Counter()
    for t in traces:
        seq=[a['tool'] for a in t.actions]
        for w in (2,3):
            for i in range(len(seq)-w+1):counts[tuple(seq[i:i+w])]+=1
    return [{"tools":list(k),"occurrences":v} for k,v in counts.items() if v>=max(2,len(traces))]

class ExperienceCompiler:
    def __init__(self,contracts,compiler_id="causal_flow_v1"): self.contracts=contracts;self.compiler_id=compiler_id
    def compile(self,skill_id:str,traces:List[TraceExample],replay_oracle:Optional[Callable[[TraceExample,List[Dict[str,Any]]],bool]]=None,description="",allow_single_trace:bool=False)->SkillCapsule:
        if len(traces)<2 and not (allow_single_trace and len(traces)==1):raise ValueError("need >=2 successful traces unless the user explicitly requests learning")
        traces=[normalize_trace(t) for t in traces]
        private={};nodes=[];all_tools=[];causal_pruned=[]
        # Causal replay: remove actions independently only if oracle says success survives for every trace.
        pruned=[]
        for ti,t in enumerate(traces):
            acts=list(t.actions);keep=[]
            for i,a in enumerate(acts):
                candidate=acts[:i]+acts[i+1:]
                unnecessary=bool(replay_oracle and replay_oracle(t,candidate))
                if unnecessary:causal_pruned.append({"trace":ti,"index":i,"tool":a["tool"]})
                else:keep.append(a)
            pruned.append(TraceExample(t.inputs,keep,t.initial_world,t.final_world,t.assertions,t.correction,t.costs))
        traces=pruned
        loop=_match_loop(traces)
        if loop:
            prefix,group_index,list_key,middles,runs=loop
            inputs_list=[t.inputs for t in traces]
            # Actions before the variable run are position-aligned because all earlier run counts are fixed.
            for i in range(prefix):
                acts=[t.actions[i] for t in traces];tool=acts[0]["tool"];all_tools.append(tool)
                nodes.append(Node(f"n{len(nodes)}","TOOL_CALL",tool,antiunify([a.get("args",{}) for a in acts],inputs_list,"",private)))
            tool=middles[0][0]["tool"];all_tools.append(tool)
            body=[Node("loop_action","TOOL_CALL",tool,_generalize_loop_args(middles,traces,list_key)).__dict__]
            nodes.append(Node(f"n{len(nodes)}","LOOP",iterable={"$input":list_key},item_var="item",body=body,meta={"max_iterations":10000,"inferred":True}))
            # Align suffix relative to the end of each variable run.
            suffixes=[t.actions[r[group_index][2]:] for t,r in zip(traces,runs)]
            if suffixes:
                slens={len(x) for x in suffixes}
                if len(slens)==1:
                    for si in range(next(iter(slens))):
                        acts=[x[si] for x in suffixes];tool=acts[0]["tool"];all_tools.append(tool)
                        nodes.append(Node(f"n{len(nodes)}","TOOL_CALL",tool,antiunify([a.get("args",{}) for a in acts],inputs_list,"",private)))
        else:
            seqs=[[a["tool"] for a in t.actions] for t in traces]
            common=seqs[0]
            for s in seqs[1:]:common=_lcs(common,s)
            # Build around common actions; optional single-tool gaps become branches when condition can be inferred.
            positions=[]
            for t in traces:
                pos=[];start=0
                for tool in common:
                    j=next((j for j in range(start,len(t.actions)) if t.actions[j]["tool"]==tool),None)
                    pos.append(j);start=j+1
                positions.append(pos)
            cursors=[0]*len(traces);inputs_list=[t.inputs for t in traces]
            for ci,tool in enumerate(common+[None]):
                ends=[positions[ti][ci] if tool is not None else len(traces[ti].actions) for ti in range(len(traces))]
                gaps=[traces[ti].actions[cursors[ti]:ends[ti]] for ti in range(len(traces))]
                sigs=[tuple(a["tool"] for a in g) for g in gaps]
                nonempty=[s for s in sigs if s]
                if nonempty and len(set(nonempty))==1 and all(len(s)<=2 for s in nonempty):
                    present=[bool(s) for s in sigs];cond=_infer_branch_condition(traces,present)
                    if cond:
                        template_idx=present.index(True);acts=gaps[template_idx];body=[]
                        for gj,a in enumerate(acts):
                            vals=[g[gj].get("args",{}) for g,p in zip(gaps,present) if p]
                            inps=[t.inputs for t,p in zip(traces,present) if p]
                            body.append(Node(f"b{ci}_{gj}","TOOL_CALL",a["tool"],antiunify(vals,inps,"",private)).__dict__);all_tools.append(a["tool"])
                        nodes.append(Node(f"n{len(nodes)}","BRANCH",condition=cond,body=body,meta={"inferred":True}))
                if tool is not None:
                    acts=[traces[ti].actions[positions[ti][ci]] for ti in range(len(traces))]
                    node_id=f"n{len(nodes)}"
                    # Data-flow induction is safe here when the common action occurs at the same trace position.
                    aligned_positions=[positions[ti][ci] for ti in range(len(traces))]
                    if len(set(aligned_positions))==1:
                        ai=aligned_positions[0];node_ids={j:f"n{j}" for j in range(ai)}
                        args=generalize_with_dataflow([a.get("args",{}) for a in acts],inputs_list,traces,ai,node_ids,private)
                    else:
                        args=antiunify([a.get("args",{}) for a in acts],inputs_list,"",private)
                    nodes.append(Node(node_id,"TOOL_CALL",tool,args));all_tools.append(tool)
                    cursors=[positions[ti][ci]+1 for ti in range(len(traces))]
        # unresolved examples are not crystallizable
        def has_unresolved(x):
            if isinstance(x,dict):return "$unresolved_examples" in x or any(has_unresolved(v) for v in x.values())
            if isinstance(x,list):return any(has_unresolved(v) for v in x)
            return False
        confidence=max(0.0,1.0-sum(has_unresolved(n.args) for n in nodes)/max(1,len(nodes))*0.5)
        permissions=_infer_permissions(all_tools,self.contracts)
        generated_tests=[{"type":"demonstration_replay","trace_index":i} for i in range(len(traces))]
        generated_tests += [{"type":"ood_parameter_values","generated":True},{"type":"permission_envelope","required":permissions},{"type":"restart_persistence","required":True}]
        post=[]
        if traces and all(len(t.assertions)==len(traces[0].assertions) for t in traces) and traces[0].assertions:
            candidate=antiunify([t.assertions for t in traces],[t.inputs for t in traces],"assertion",private)
            if not has_unresolved(candidate):post=candidate
        return SkillCapsule(
            id=skill_id,version=1,description=description,inputs=_input_schema(traces),outputs={},nodes=nodes,postconditions=post,
            permissions=permissions,provenance={"compiler":self.compiler_id,"demonstrations":len(traces),"causal_pruned":causal_pruned,"normalization":"canonical-tool-dataflow","repeated_subsequences":repeated_subsequences(traces)},
            tests=generated_tests,reliability={"successes":0,"failures":0,"score":confidence},private_bindings=private,
            cost_profile={"compiled_nodes":len(nodes),"demonstrations":len(traces),"estimated_runtime_nodes":len(nodes)},
            portability={"mode":"PORTABLE","private_binding_keys":sorted(private)},tags=sorted(set(all_tools))
        )

from __future__ import annotations
import re,time,copy
from typing import Any,Dict,List
from .ir import SkillCapsule,Node,validate_capsule,validate_value_against_schema
from .permissions import PermissionKernel

_VAR=re.compile(r"\$\{([^}]+)\}")

def _get_path(obj,path):
    cur=obj
    if path in (None,""): return cur
    for p in str(path).split("."):
        if isinstance(cur,dict): cur=cur[p]
        elif isinstance(cur,list): cur=cur[int(p)]
        else: cur=getattr(cur,p)
    return cur

def resolve(v,ctx):
    if isinstance(v,dict):
        if "$input" in v:return _get_path(ctx["inputs"],v["$input"])
        if "$binding" in v:return _get_path(ctx["bindings"],v["$binding"])
        if "$node" in v:
            spec=v["$node"]; return _get_path(ctx["outputs"][spec["id"]],spec.get("path"))
        if "$item" in v:return _get_path(ctx["locals"].get(v["$item"]),v.get("path"))
        if "$template" in v:
            def sub(m):
                k=m.group(1)
                if k.startswith("binding."): return str(_get_path(ctx["bindings"],k[8:]))
                if k.startswith("local."): return str(_get_path(ctx["locals"],k[6:]))
                return str(_get_path(ctx["inputs"],k))
            return _VAR.sub(sub,v["$template"])
        return {k:resolve(x,ctx) for k,x in v.items()}
    if isinstance(v,list):return [resolve(x,ctx) for x in v]
    return v

def eval_cond(c,ctx):
    if c is None:return True
    if isinstance(c,bool):return c
    if isinstance(c,dict):
        op=c.get("op","truthy")
        if op=="and":return all(eval_cond(x,ctx) for x in c["args"])
        if op=="or":return any(eval_cond(x,ctx) for x in c["args"])
        if op=="not":return not eval_cond(c["arg"],ctx)
        l=resolve(c.get("left"),ctx)
        r=resolve(c.get("right"),ctx) if "right" in c else None
        return {"eq":lambda:l==r,"ne":lambda:l!=r,"gt":lambda:l>r,"ge":lambda:l>=r,"lt":lambda:l<r,"le":lambda:l<=r,
                "in":lambda:l in r,"truthy":lambda:bool(l),"exists":lambda:l is not None}[op]()
    return bool(resolve(c,ctx))

class VMFailure(RuntimeError): pass

class SkillVM:
    def __init__(self,tools,permission_kernel:PermissionKernel,registry=None):
        self.tools=tools;self.permissions=permission_kernel;self.registry=registry;self.last_journal=[];self.shell_calls=0
    def dry_run(self,skill,inputs,private_bindings=None):
        bindings={**skill.private_bindings,**(private_bindings or {})}
        def binding_refs(v):
            out=[]
            if isinstance(v,dict):
                if "$binding" in v:out.append(v["$binding"])
                for x in v.values():out.extend(binding_refs(x))
            elif isinstance(v,list):
                for x in v:out.extend(binding_refs(x))
            return out
        refs=[];irreversible=[]
        def walk(nodes):
            for raw in nodes:
                n=raw if isinstance(raw,Node) else Node(**raw)
                refs.extend(binding_refs(n.args))
                if n.kind=="TOOL_CALL" and n.tool in self.tools.contracts and self.tools.contract(n.tool).side_effect=="IRREVERSIBLE_OR_HIGH_IMPACT":irreversible.append(n.node_id)
                walk(n.body);walk(n.else_body)
        walk(skill.nodes)
        unresolved=sorted(set(refs)-set(bindings))
        result=None;error=None
        if not unresolved:
            try:result=self.execute(skill,inputs,private_bindings,dry_run=True,confirmed=True)
            except Exception as e:error=f"{type(e).__name__}: {e}"
        return {"ok":error is None and not unresolved,"permissions":skill.permissions,"unresolved_bindings":unresolved,"irreversible_steps":irreversible,"estimated_node_count":len(skill.nodes),"plan":result,"error":error}
    def execute(self,skill:SkillCapsule,inputs:dict,private_bindings=None,dry_run=False,confirmed=False):
        validate_capsule(skill,self.tools.contracts)
        for k,s in skill.inputs.items():
            if k not in inputs and not s.get("optional",False): raise VMFailure(f"missing input {k}")
            if k in inputs: validate_value_against_schema(inputs[k],s,f"input.{k}")
        ctx={"inputs":inputs,"bindings":{**skill.private_bindings,**(private_bindings or {})},"outputs":{},"locals":{},"emitted":{},"confirmed":confirmed,"dry_run":dry_run}
        for p in skill.preconditions:
            if not eval_cond(p,ctx): raise VMFailure("precondition failed")
        journal=[]; audit=[]; t0=time.perf_counter_ns()
        try:
            self._exec_nodes(skill.nodes,ctx,journal,audit,skill)
            for p in skill.postconditions:
                if not eval_cond(p,ctx): raise VMFailure("postcondition failed")
            ok=True
        except Exception:
            if skill.rollback.get("policy","ON_FAILURE")=="ON_FAILURE" and not dry_run:
                for token in reversed(journal): self.tools.rollback(token)
            ok=False; self.last_journal=audit; raise
        self.last_journal=audit
        return {"ok":ok,"outputs":ctx["outputs"],"emitted":ctx["emitted"],"journal":audit,"elapsed_us":(time.perf_counter_ns()-t0)/1000.0,"shell_calls":self.shell_calls}
    def _node_from(self,x): return x if isinstance(x,Node) else Node(**x)
    def _exec_nodes(self,nodes,ctx,journal,audit,skill):
        for raw in nodes:
            n=self._node_from(raw)
            if n.condition is not None and not eval_cond(n.condition,ctx): continue
            if n.kind=="TOOL_CALL":
                c=self.tools.contract(n.tool); self.permissions.authorize(c.permissions,c.side_effect,ctx["confirmed"],skill.id,n.node_id)
                args=resolve(n.args,ctx);out,rb=self.tools.call(n.tool,args,dry_run=ctx["dry_run"]);ctx["outputs"][n.node_id]=out
                if rb:journal.append(rb)
                audit.append({"node":n.node_id,"kind":n.kind,"tool":n.tool,"args":args,"rollback":bool(rb)})
            elif n.kind=="TRANSFORM":
                op=n.meta.get("op"); args=resolve(n.args,ctx)
                if op=="identity":out=args.get("value")
                elif op=="len":out=len(args["value"])
                elif op=="get":out=_get_path(args["value"],args["path"])
                elif op=="format":out=str(args["template"]).format(**args.get("values",{}))
                else: raise VMFailure(f"unknown transform {op}")
                ctx["outputs"][n.node_id]={"value":out};audit.append({"node":n.node_id,"kind":n.kind})
            elif n.kind=="ASSERT":
                if not eval_cond(n.condition,ctx):raise VMFailure(f"assertion {n.node_id} failed")
                audit.append({"node":n.node_id,"kind":n.kind})
            elif n.kind=="BRANCH":
                branch=n.body if eval_cond(n.condition,ctx) else n.else_body;self._exec_nodes(branch,ctx,journal,audit,skill)
                audit.append({"node":n.node_id,"kind":n.kind,"taken":"then" if branch is n.body else "else"})
            elif n.kind=="LOOP":
                seq=resolve(n.iterable,ctx)
                if not isinstance(seq,list):raise VMFailure("loop iterable must be list")
                max_iter=int(n.meta.get("max_iterations",10000))
                if len(seq)>max_iter:raise VMFailure("loop limit exceeded")
                for i,item in enumerate(seq):
                    ctx["locals"][n.item_var]=item;ctx["locals"]["index"]=i;self._exec_nodes(n.body,ctx,journal,audit,skill)
                ctx["locals"].pop(n.item_var,None);audit.append({"node":n.node_id,"kind":n.kind,"iterations":len(seq)})
            elif n.kind=="PARALLEL":
                self._exec_nodes(n.body,ctx,journal,audit,skill);audit.append({"node":n.node_id,"kind":n.kind,"mode":"deterministic_serial_cpu"})
            elif n.kind=="WAIT": audit.append({"node":n.node_id,"kind":n.kind,"wait":"simulated"})
            elif n.kind=="EMIT":
                emitted=resolve(n.args,ctx)
                if isinstance(emitted,dict):ctx["emitted"].update(emitted)
                else:ctx["emitted"][n.node_id]=emitted
                audit.append({"node":n.node_id,"kind":n.kind})
            elif n.kind=="CALL_SKILL":
                if not self.registry:raise VMFailure("registry required")
                dep=self.registry.latest(n.skill_id,statuses={"active","verified"});sub_inputs=resolve(n.args,ctx);r=self.execute(dep,sub_inputs,confirmed=ctx["confirmed"]);ctx["outputs"][n.node_id]=r
                audit.append({"node":n.node_id,"kind":n.kind,"skill":n.skill_id})
            elif n.kind=="REQUEST_CONFIRMATION":
                if not ctx["confirmed"]: raise VMFailure("confirmation required")
            elif n.kind=="FAIL": raise VMFailure(n.meta.get("message","skill failure"))
            else: raise VMFailure(f"unsupported node {n.kind}")

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Set, Dict, Any

class PermissionDenied(RuntimeError): pass
class ConfirmationRequired(RuntimeError): pass

@dataclass
class PermissionKernel:
    granted:Set[str]=field(default_factory=set)
    standing:Set[str]=field(default_factory=set)
    audit:list=field(default_factory=list)
    def authorize(self,permissions,side_effect,confirmed=False,skill_id=None,node_id=None):
        missing=set(permissions)-set(self.granted)
        if missing:
            self.audit.append({"decision":"DENY","missing":sorted(missing),"skill":skill_id,"node":node_id})
            raise PermissionDenied(sorted(missing))
        if side_effect=="IRREVERSIBLE_OR_HIGH_IMPACT" and not confirmed and not set(permissions)<=set(self.standing):
            self.audit.append({"decision":"CONFIRM","skill":skill_id,"node":node_id,"permissions":permissions})
            raise ConfirmationRequired(permissions)
        self.audit.append({"decision":"ALLOW","skill":skill_id,"node":node_id,"permissions":permissions})
        return True
    def grant(self,*scopes): self.granted.update(scopes)
    def revoke(self,*scopes): self.granted.difference_update(scopes);self.standing.difference_update(scopes)
    def grant_standing(self,*scopes):
        if not set(scopes)<=self.granted: raise PermissionDenied("standing authorization requires granted scope")
        self.standing.update(scopes)

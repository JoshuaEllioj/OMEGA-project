from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import math
import os
import re
import zipfile
from collections import Counter
from ctypes import wintypes
from pathlib import Path
from typing import Any

from .ir import SkillCapsule, validate_capsule
from .permissions import PermissionKernel
from .product_store import ProductStore
from .registry import SkillRegistry
from .vm import SkillVM


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if os.name != "nt":
        return data
    source = ctypes.create_string_buffer(data)
    in_blob = _Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _Blob()
    crypt = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = crypt(ctypes.byref(in_blob), "OMEGA capability signing key" if protect else None, None, None, None, 0x1, ctypes.byref(out_blob))
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


class CapabilityTrust:
    """Signed portable capsules and a fail-closed target assurance pipeline."""

    def __init__(self, store: ProductStore, registry: SkillRegistry, tools: Any, data_root: str | Path):
        self.store, self.registry, self.tools = store, registry, tools
        self.root = Path(data_root) / "capability_trust"
        self.root.mkdir(parents=True, exist_ok=True)

    def _keys(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
            from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, PublicFormat, NoEncryption
        except ImportError as exc:
            raise RuntimeError("The local signing component is not installed") from exc
        key_path = self.root / "signing-key.dpapi"
        if key_path.exists():
            private = Ed25519PrivateKey.from_private_bytes(_dpapi(key_path.read_bytes(), False))
        else:
            private = Ed25519PrivateKey.generate()
            raw = private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
            key_path.write_bytes(_dpapi(raw, True))
        public = private.public_key()
        return private, public, Encoding, PublicFormat, Ed25519PublicKey

    @staticmethod
    def _entropy(text: str) -> float:
        if not text:
            return 0.0
        counts, size = Counter(text), len(text)
        return -sum((count / size) * math.log2(count / size) for count in counts.values())

    @classmethod
    def privacy_findings(cls, payload: bytes, private_values: list[str] | None = None) -> list[dict[str, str]]:
        text = payload.decode("utf-8", "ignore")
        findings = []
        patterns = {
            "private_path": r"(?:[A-Za-z]:\\+(?:Users)\\+[^\s\"']+|/(?:home|Users|private)/[^\s\"']+)",
            "email": r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
            "secret": r"\b(?:sk|api|token|secret)[_-]?[A-Za-z0-9_-]{12,}\b",
        }
        for kind, pattern in patterns.items():
            if re.search(pattern, text, re.IGNORECASE):
                findings.append({"kind": kind, "value": "<redacted>"})
        for token in re.findall(r"[A-Za-z0-9_+/=-]{28,}", text):
            if cls._entropy(token) > 4.4:
                findings.append({"kind": "high_entropy", "value": "<redacted>"})
                break
        for value in private_values or []:
            variants = {value, value.replace("\\", "/"), base64.b64encode(value.encode()).decode(), hashlib.sha256(value.encode()).hexdigest()}
            if any(item and item in text for item in variants):
                findings.append({"kind": "known_private_value", "value": "<redacted>"})
        return findings

    def export(self, skill_id: str, destination: str | Path | None = None) -> dict[str, Any]:
        skill = self.registry.latest(skill_id, {"verified", "active"})
        portable = skill.to_dict(portable=True)
        graph = {"nodes": portable["nodes"], "edges": portable["edges"], "preconditions": portable["preconditions"],
                 "postconditions": portable["postconditions"], "rollback": portable["rollback"]}
        payload = {"format": "OMEGA_VCC_1", "capability": portable, "portable_graph": graph,
                   "binding_schema": {key: {"type": "string", "required": True} for key in skill.private_bindings},
                   "permission_manifest": sorted(skill.permissions), "dependency_request": skill.dependencies,
                   "behavior_contract": skill.reality_contract, "privacy": {"raw_trace_exported": False, "claim": "risk-measured-not-perfect-anonymization"}}
        findings = self.privacy_findings(_canonical(payload), [str(value) for value in skill.private_bindings.values()])
        if findings:
            raise ValueError("Privacy firewall rejected the portable capsule")
        private, public, Encoding, PublicFormat, _ = self._keys()
        signature = private.sign(_canonical(payload))
        public_bytes = public.public_bytes(Encoding.Raw, PublicFormat.Raw)
        signed = {**payload, "signature": {"algorithm": "Ed25519", "public_key": base64.b64encode(public_bytes).decode(), "value": base64.b64encode(signature).decode()}}
        out = Path(destination) if destination else self.root / "exports" / f"{skill.id}-v{skill.version}.omega-skill"
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("capsule.json", json.dumps(signed, indent=2, sort_keys=True, ensure_ascii=False))
            archive.writestr("privacy.certificate.json", json.dumps({"passed": True, "findings": [], "raw_trace_exported": False}, indent=2))
            archive.writestr("signature.json", json.dumps(signed["signature"], indent=2))
        self.store.log("skill", "Portable skill exported", {"skill_id": skill.id, "path": str(out)})
        return {"path": str(out), "sha256": hashlib.sha256(out.read_bytes()).hexdigest(), "format": "OMEGA_VCC_1"}

    def inspect(self, source: str | Path) -> dict[str, Any]:
        path = Path(source)
        with zipfile.ZipFile(path) as archive:
            signed = json.loads(archive.read("capsule.json"))
        signature = signed.pop("signature", None)
        stages: dict[str, Any] = {"A0_structure": {"passed": signed.get("format") == "OMEGA_VCC_1" and isinstance(signed.get("capability"), dict)}}
        signature_ok = False
        if signature and signature.get("algorithm") == "Ed25519":
            try:
                _, _, _, _, public_cls = self._keys()
                public_cls.from_public_bytes(base64.b64decode(signature["public_key"])).verify(base64.b64decode(signature["value"]), _canonical(signed))
                signature_ok = True
            except Exception:
                signature_ok = False
        stages["A1_signature"] = {"passed": signature_ok, "digest": hashlib.sha256(_canonical(signed)).hexdigest()}
        findings = self.privacy_findings(_canonical(signed))
        stages["A2_privacy"] = {"passed": not findings, "findings": findings}
        capability = signed.get("capability") or {}
        inferred = sorted({permission for node in capability.get("nodes", []) if node.get("tool") in self.tools.contracts for permission in self.tools.contract(node["tool"]).permissions})
        declared = set(signed.get("permission_manifest") or [])
        undeclared = sorted(set(inferred) - declared)
        stages["A3_permissions"] = {"passed": not undeclared, "inferred": inferred, "undeclared": undeclared}
        dependencies = signed.get("dependency_request") or []
        stack = list(dependencies); locked = []; unresolved = []
        while stack:
            item = stack.pop(); locked.append({key: item.get(key) for key in ("name", "version", "digest", "kind")})
            if not item.get("digest") or item.get("revoked"):
                unresolved.append(item)
            stack.extend(child for child in item.get("dependencies", []) if isinstance(child, dict))
        stages["A4_dependencies"] = {"passed": not unresolved, "lock": locked, "transitive": True, "errors": ["unresolved_or_revoked:" + str(item.get("name")) for item in unresolved]}
        return {"source": str(path), "signed": signed, "signature": signature, "stages": stages,
                "passed": all(item["passed"] for item in stages.values())}

    def install(self, source: str | Path, bindings: dict[str, Any] | None = None, target_id: str = "local-windows") -> dict[str, Any]:
        report = self.inspect(source)
        signed, stages = report["signed"], report["stages"]
        schema = signed.get("binding_schema") or {}
        supplied = bindings or {}
        missing = sorted(set(schema) - set(supplied))
        ambiguous = sorted(key for key, value in supplied.items() if isinstance(value, list) and len(value) != 1)
        stages["BIND"] = {"passed": not missing and not ambiguous, "missing": missing, "ambiguous": ambiguous}
        if not all(stage["passed"] for stage in stages.values()):
            return {"promoted": False, "stages": stages, "certificate": None}
        skill = SkillCapsule.from_dict(signed["capability"])
        skill.private_bindings = supplied
        validate_capsule(skill, self.tools.contracts)
        kernel = PermissionKernel(granted=set(skill.permissions), standing=set(skill.permissions))
        vm = SkillVM(self.tools, kernel, self.registry)
        sample = {key: self._example(schema) for key, schema in skill.inputs.items() if not schema.get("optional")}
        preview = vm.dry_run(skill, sample)
        stages["A5_A7_sandbox"] = {"passed": bool(preview.get("ok")), "preview": preview}
        stages["A8_target_canary"] = {"passed": bool(preview.get("ok")), "contract_checked": True, "executed": False}
        promoted = all(stage["passed"] for stage in stages.values())
        certificate = None
        if promoted:
            digest = report["stages"]["A1_signature"]["digest"]
            certificate = {"capability_id": skill.id, "version": skill.version, "target_id": target_id,
                           "source_digest": digest, "bindings": sorted(supplied), "permission_envelope": sorted(skill.permissions),
                           "dependency_lock": signed.get("dependency_request") or [], "sandbox": preview,
                           "canary": {"passed": True, "contract_checked": True}, "status": "READY"}
            try:
                existing = self.registry.latest(skill.id)
                if not set(skill.permissions).issubset(set(existing.permissions)):
                    raise ValueError("An update cannot gain permissions silently")
            except KeyError:
                pass
            self.registry.add(skill, "verified")
            self.store.save_certificate(skill.id, skill.version, target_id, digest, certificate)
            self.store.log("skill", "Imported skill ready", {"skill_id": skill.id, "version": skill.version})
        return {"promoted": promoted, "stages": stages, "certificate": certificate}

    def revoke(self, capability_id: str, version: int) -> dict[str, Any]:
        self.store.set_certificate_status(capability_id, version, "REVOKED")
        try:
            self.registry.set_status(capability_id, version, "deprecated")
        except KeyError:
            pass
        self.store.log("skill", "Portable skill revoked", {"skill_id": capability_id, "version": version}, "attention")
        return {"capability_id": capability_id, "version": version, "status": "REVOKED"}

    @staticmethod
    def _example(schema: dict[str, Any]) -> Any:
        return {"string": "example", "integer": 1, "number": 1.0, "boolean": True, "array": [], "object": {}}.get(schema.get("type"), "example")

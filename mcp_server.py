#!/usr/bin/env python3
"""Local-first, fail-closed MCP server for Sovereignty AI Studio."""
from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from backend.mcp.gate_receipt_verifier import GateOneReceiptVerifier
from backend.mcp.genesis_task_envelope_verifier import GenesisTaskEnvelopeVerifier
from backend.mcp.mcp_governance import (
    CapabilityRecord,
    IdentityContext,
    MCPAuthorityAdapter,
    OperationRequest,
    AuditRecorder,
)
from sovereign.scar.durable import DurableSCARLedger

PROTOCOL_VERSION = "2025-03-26"
MAX_FILE_BYTES = 1_000_000
MAX_LIST_RESULTS = 200
VALID_MODES = frozenset({"offline", "hybrid", "online", "ghost"})
REPOSITORY_ROOT = Path(__file__).resolve().parent
POLICY_PATH = REPOSITORY_ROOT / "mcp_policy.json"
SENSITIVE_FILE_NAMES = frozenset({".env", ".sg_token_key", ".sg_token_store"})
SENSITIVE_FILE_SUFFIXES = frozenset({".key", ".pem", ".p12", ".pfx"})
CAPABILITY_IDS = {
    "workspace_list": "cap-workspace-list",
    "workspace_read": "cap-workspace-read",
    "workspace_analyze": "cap-workspace-analyze",
    "workspace_repo_status": "cap-workspace-repo-status",
}


class WorkspaceAnalysisHelper:
    def analyze(self, file_path: Path, relative_path: str) -> dict[str, Any]:
        source = file_path.read_text("utf-8")
        diagnostics = self._syntax_diagnostics(source, file_path.suffix, relative_path)
        diagnostics.extend(self._cleanup_diagnostics(source, file_path.suffix, relative_path))
        return {
            "path": relative_path,
            "language": self._language_name(file_path.suffix),
            "diagnostics": diagnostics,
            "writeAccess": "disabled; review and apply fixes explicitly in the agent branch",
        }

    @staticmethod
    def _language_name(suffix: str) -> str:
        return {".py": "python", ".json": "json"}.get(suffix.lower(), "text")

    def _syntax_diagnostics(self, source: str, suffix: str, relative_path: str) -> list[dict[str, Any]]:
        try:
            if suffix.lower() == ".py":
                compile(source, relative_path, "exec")
            elif suffix.lower() == ".json":
                json.loads(source)
            else:
                return []
        except (SyntaxError, json.JSONDecodeError) as error:
            return [{
                "file": relative_path,
                "line": error.lineno or 1,
                "column": error.offset or 1,
                "severity": "error",
                "rule": "syntax-error",
                "message": error.msg,
                "suggestedAction": "Correct the reported syntax before applying any other cleanup.",
            }]
        return []

    @staticmethod
    def _cleanup_diagnostics(source: str, suffix: str, relative_path: str) -> list[dict[str, Any]]:
        diagnostics: list[dict[str, Any]] = []
        for line_number, line in enumerate(source.splitlines(), start=1):
            if line.rstrip(" \t") != line:
                diagnostics.append({
                    "file": relative_path,
                    "line": line_number,
                    "column": len(line.rstrip(" \t")) + 1,
                    "severity": "warning",
                    "rule": "trailing-whitespace",
                    "message": "Line contains trailing whitespace.",
                    "suggestedAction": "Remove trailing spaces or tabs.",
                })
            if suffix.lower() == ".py" and line.startswith("\t"):
                diagnostics.append({
                    "file": relative_path,
                    "line": line_number,
                    "column": 1,
                    "severity": "warning",
                    "rule": "tab-indentation",
                    "message": "Python indentation starts with a tab.",
                    "suggestedAction": "Use spaces consistently for Python indentation.",
                })
        return diagnostics


class SovereignMCPServer:
    """Bounded read-only MCP provider with an explicit trusted-session boundary."""

    def __init__(
        self,
        workspace: Path | None = None,
        mode: str | None = None,
        identity_context: IdentityContext | None = None,
        policy: dict[str, Any] | None = None,
        *,
        gate_receipt_verifier: GateOneReceiptVerifier | None = None,
        genesis_envelope_verifier: GenesisTaskEnvelopeVerifier | None = None,
        owner_identity: str | None = None,
        scar_ledger: DurableSCARLedger | None = None,
        require_gate_receipt: bool = False,
        require_durable_scar: bool = False,
    ) -> None:
        requested_workspace = workspace or Path(os.environ.get("SG_MCP_WORKSPACE", REPOSITORY_ROOT))
        self.workspace = requested_workspace.resolve()
        requested_mode = mode or os.environ.get("SG_MCP_MODE", "offline")
        self.mode = requested_mode if requested_mode in VALID_MODES else "offline"
        # Identity and authorization are injected by a trusted host or verified
        # from a GateOne receipt. Environment values alone are never identity.
        self.identity_context = identity_context
        self.gate_receipt_verifier = gate_receipt_verifier
        self.genesis_envelope_verifier = genesis_envelope_verifier
        self.owner_identity = owner_identity or os.environ.get("SOVEREIGN_OWNER_ID", "")
        self.require_gate_receipt = require_gate_receipt
        self.scar_ledger = scar_ledger
        self.require_durable_scar = require_durable_scar
        self.policy = policy if policy is not None else self._load_policy()
        audit = AuditRecorder(
            durable_ledger=scar_ledger,
            require_durable=require_durable_scar,
        )
        self.authority = MCPAuthorityAdapter(self.policy, audit=audit)

    @staticmethod
    def _load_policy() -> dict[str, Any]:
        try:
            return json.loads(POLICY_PATH.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"version": "missing", "capabilities": {}}

    def handle(self, request: dict[str, Any]) -> dict[str, Any] | None:
        method = request.get("method")
        request_id = request.get("id")
        if not isinstance(method, str) or request.get("jsonrpc") != "2.0":
            return self._error(request_id, -32600, "Invalid Request")
        if method == "notifications/initialized":
            return None
        if method == "initialize":
            return self._result(request_id, {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "sovereignty-ai-studio", "version": "1.2.0"},
            })
        if method == "tools/list":
            return self._result(request_id, {"tools": self._tools()})
        if method == "tools/call":
            params = request.get("params", {})
            if not isinstance(params, dict):
                return self._error(request_id, -32602, "Invalid tool parameters")
            return self._call_tool(request_id, params)
        return self._error(request_id, -32601, f"Method not found: {method}")

    def _tools(self) -> list[dict[str, Any]]:
        receipt_properties = {
            "task_id": {"type": "string", "minLength": 1},
            "task_envelope": {"type": "object"},
            "gate_authorization": {"type": "object"},
        }
        def schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
            return {
                "type": "object",
                "properties": {**properties, **receipt_properties},
                "required": list(required or []) + ["task_id", "task_envelope", "gate_authorization"],
                "additionalProperties": False,
            }
        return [
            {"name": "sovereignty_status", "description": "Report local MCP security boundaries.",
             "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
            {"name": "workspace_list", "description": "List non-hidden files below the configured local workspace.",
             "inputSchema": schema({"path": {"type": "string"}})},
            {"name": "workspace_read", "description": "Read a UTF-8 text file below the configured local workspace.",
             "inputSchema": schema({"path": {"type": "string"}}, ["path"])},
            {"name": "workspace_analyze", "description": "Read-only local syntax and cleanup analysis.",
             "inputSchema": schema({"path": {"type": "string"}}, ["path"])},
            {"name": "workspace_repo_status", "description": "Return read-only Git status metadata.",
             "inputSchema": schema({})},
        ]

    def _call_tool(self, request_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return self._error(request_id, -32602, "Tool name must be a string and arguments an object")

        if name == "sovereignty_status":
            try:
                self._validate_arguments(arguments, set())
            except ValueError as error:
                return self._error(request_id, -32602, str(error))
            payload = {
                "mode": self.mode,
                "workspace": str(self.workspace),
                "network": "disabled by this MCP server",
                "credentials": "not accepted, stored, or transmitted",
                "writes": "disabled; this server only proposes diagnostics",
                "authorization": "workspace operations require a verified Genesis v3 envelope and GateOne v2 signed receipt",
                "genesis_envelope_verifier": "configured" if self.genesis_envelope_verifier is not None else "blocked",
                "gate_receipt_verifier": "configured" if self.gate_receipt_verifier is not None else "blocked",
                "durable_scar": "configured" if self.scar_ledger is not None else "blocked",
            }
            return self._result(request_id, {"content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}], "isError": False})

        allowed_tools = {"workspace_list", "workspace_read", "workspace_analyze", "workspace_repo_status"}
        if name not in allowed_tools:
            return self._error(request_id, -32602, f"Unknown tool: {name}")

        verified = None
        verified_envelope = None
        task_id = arguments.get("task_id")
        receipt = arguments.get("gate_authorization")
        task_envelope = arguments.get("task_envelope")
        workspace_arguments = {
            key: value for key, value in arguments.items()
            if key not in {"task_id", "task_envelope", "gate_authorization"}
        }
        if self.require_durable_scar and self.scar_ledger is None:
            return self._authorization_failure(request_id, "durable SCAR root-of-trust provider unavailable")

        if self.require_gate_receipt:
            if (
                self.gate_receipt_verifier is None
                or self.genesis_envelope_verifier is None
                or not self.owner_identity
                or not isinstance(task_id, str) or not task_id
                or not isinstance(receipt, dict)
                or not isinstance(task_envelope, dict)
            ):
                return self._authorization_failure(
                    request_id, "Genesis envelope verifier, GateOne verifier, owner, task, or receipt unavailable"
                )
            verified_envelope = self.genesis_envelope_verifier.verify(
                task_envelope,
                task_id=task_id,
                operation=name,
                target=f"sovereignty-mcp://{name}",
                payload=workspace_arguments,
            )
            if verified_envelope is None:
                return self._authorization_failure(request_id, "Genesis task-envelope verification failed")
            verified = self.gate_receipt_verifier.verify(
                receipt,
                task_id=task_id,
                task_digest=verified_envelope.digest,
                capability_id=CAPABILITY_IDS[name],
                capability=name,
            )
            if (
                verified is None
                or verified.identity_id != self.owner_identity
                or verified.identity_id != verified_envelope.identity_id
                or verified.task_digest != verified_envelope.digest
            ):
                return self._authorization_failure(request_id, "GateOne v2 receipt verification failed")
            identity = IdentityContext(
                identity_id=verified.identity_id,
                authenticated=True,
                attestation={
                    "trust_boundary": "local-only",
                    "network": False,
                    "credentials": False,
                    "mutation": False,
                    "shell": False,
                    "genesis_task_envelope_verified": True,
                    "genesis_task_digest": verified_envelope.digest,
                    "gate_receipt_verified": True,
                    "gate_receipt_digest": verified.digest,
                    "gate_authorization_id": verified.authorization_id,
                },
            )
        else:
            identity = self.identity_context or IdentityContext(
                identity_id="",
                authenticated=False,
                attestation={},
            )

        operation_request = OperationRequest(
            request_id=str(request_id) if request_id is not None else "",
            identity=identity,
            capability=CapabilityRecord(
                capability_id=name,
                active=True,
                grant_id=verified.capability_id if verified else "",
                scope=name if verified else "",
            ),
            operation=name,
            mode=self.mode,
            workspace=str(self.workspace),
            task_id=verified.task_id if verified else task_id,
            authorization_id=verified.authorization_id if verified else "",
            receipt_digest=verified.digest if verified else "",
        )
        decision = self.authority.authorize(operation_request)
        if decision.decision != "ALLOW":
            return self._authorization_result(request_id, decision)

        try:
            if name == "workspace_list":
                self._validate_arguments(workspace_arguments, {"path"})
                payload = self._list_workspace(workspace_arguments.get("path", ""))
            elif name == "workspace_read":
                self._validate_arguments(workspace_arguments, {"path"}, {"path"})
                payload = self._read_workspace(workspace_arguments.get("path"))
            elif name == "workspace_analyze":
                self._validate_arguments(workspace_arguments, {"path"}, {"path"})
                payload = self._analyze_workspace(workspace_arguments["path"])
            else:
                self._validate_arguments(workspace_arguments, set())
                payload = self._repo_status()
        except (OSError, ValueError) as error:
            try:
                self.authority.audit.record_execution(request=operation_request, result="EXECUTION_ERROR")
            except Exception:
                return self._authorization_failure(request_id, "SCAR persistence failed after execution error")
            return self._result(request_id, {"content": [{"type": "text", "text": str(error)}], "isError": True})

        try:
            self.authority.audit.record_execution(request=operation_request, result="SUCCESS")
        except Exception:
            return self._authorization_failure(request_id, "SCAR persistence failed after execution")
        if verified is not None:
            payload["authorization"] = {
                "issuer": "gateone",
                "authorization_id": verified.authorization_id,
                "task_id": verified.task_id,
                "identity_id": verified.identity_id,
                "capability_id": verified.capability_id,
                "policy_hash": verified.policy_hash,
                "provenance_sequence": verified.provenance_sequence,
                "task_digest": verified.task_digest,
                "genesis_envelope_digest": verified_envelope.digest,
                "receipt_digest": verified.digest,
                "signature_algorithm": "ML-DSA-87",
                "hash_algorithm": "BLAKE3-512",
                "verified": True,
            }
        return self._result(request_id, {"content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}], "isError": False})

    @staticmethod
    def _authorization_result(request_id: Any, decision: Any) -> dict[str, Any]:
        return SovereignMCPServer._result(request_id, {
            "content": [{"type": "text", "text": json.dumps({
                "error": "authorization_denied",
                "decision": decision.decision,
                "request_id": decision.request_id,
                "reason": decision.reason,
                "policy_version": decision.policy_version,
            }, sort_keys=True)}],
            "isError": True,
        })

    @staticmethod
    def _authorization_failure(request_id: Any, reason: str) -> dict[str, Any]:
        return SovereignMCPServer._result(request_id, {
            "content": [{"type": "text", "text": json.dumps({
                "error": "authorization_boundary_failure", "reason": reason,
            }, sort_keys=True)}],
            "isError": True,
        })

    @staticmethod
    def _validate_arguments(arguments: dict[str, Any], allowed: set[str], required: set[str] | None = None) -> None:
        unexpected = set(arguments).difference(allowed)
        if unexpected:
            raise ValueError(f"Unsupported tool arguments: {', '.join(sorted(unexpected))}")
        missing = (required or set()).difference(arguments)
        if missing:
            raise ValueError(f"Missing required tool arguments: {', '.join(sorted(missing))}")

    def _resolve_workspace_path(self, relative_path: Any) -> Path:
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError("A non-empty relative path is required")
        candidate = (self.workspace / relative_path).resolve()
        try:
            candidate.relative_to(self.workspace)
        except ValueError as error:
            raise ValueError("Path must remain within the configured workspace") from error
        relative_candidate = candidate.relative_to(self.workspace)
        if self._is_restricted_path(relative_candidate):
            raise ValueError("Hidden and sensitive files are not available through this MCP server")
        return candidate

    @staticmethod
    def _is_restricted_path(relative_path: Path) -> bool:
        return any(part.startswith(".") for part in relative_path.parts) or relative_path.name.lower() in SENSITIVE_FILE_NAMES or relative_path.suffix.lower() in SENSITIVE_FILE_SUFFIXES

    def _list_workspace(self, relative_path: Any) -> dict[str, Any]:
        directory = self.workspace if relative_path == "" else self._resolve_workspace_path(relative_path)
        if not directory.is_dir():
            raise ValueError("Path is not a directory")
        files: list[str] = []
        for item in directory.rglob("*"):
            if len(files) >= MAX_LIST_RESULTS:
                break
            relative_item = item.relative_to(self.workspace)
            if item.is_file() and not self._is_restricted_path(relative_item):
                resolved = item.resolve()
                if resolved.is_relative_to(self.workspace):
                    files.append(str(resolved.relative_to(self.workspace)))
        return {"files": sorted(files), "truncated": len(files) == MAX_LIST_RESULTS}

    def _read_workspace(self, relative_path: Any) -> dict[str, str]:
        file_path = self._resolve_workspace_path(relative_path)
        if not file_path.is_file():
            raise ValueError("Path is not a file")
        if file_path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds {MAX_FILE_BYTES} byte read limit")
        return {"path": str(file_path.relative_to(self.workspace)), "content": file_path.read_text("utf-8")}

    def _analyze_workspace(self, relative_path: Any) -> dict[str, Any]:
        file_path = self._resolve_workspace_path(relative_path)
        if not file_path.is_file():
            raise ValueError("Path is not a file")
        if file_path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds {MAX_FILE_BYTES} byte analysis limit")
        return WorkspaceAnalysisHelper().analyze(file_path, str(file_path.relative_to(self.workspace)))

    def _repo_status(self) -> dict[str, Any]:
        def _run(*args: str) -> str:
            try:
                env = os.environ.copy()
                env.update({
                    "GIT_OPTIONAL_LOCKS": "0",
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull,
                })
                result = subprocess.run(
                    ["git", "-C", str(self.workspace), "--no-optional-locks", *args],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                    env=env,
                )
                return result.stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                return ""
        branch = _run("rev-parse", "--abbrev-ref", "HEAD") or "unknown"
        commit_full = _run("log", "--format=%H", "-1")
        porcelain = _run("status", "--porcelain")
        staged = [line for line in porcelain.splitlines() if len(line) >= 2 and line[0] not in (" ", "?", "!")]
        unstaged = [line for line in porcelain.splitlines() if len(line) >= 2 and line[1] not in (" ", "?", "!")]
        untracked = [line for line in porcelain.splitlines() if line.startswith("??")]
        return {
            "branch": branch,
            "commit": commit_full[:16] if commit_full else "unknown",
            "staged_count": len(staged),
            "unstaged_count": len(unstaged),
            "untracked_count": len(untracked),
            "clean": not (staged or unstaged or untracked),
            "workspace": str(self.workspace),
            "shell_access": "disabled; git is invoked with fixed read-only arguments only",
        }

    @staticmethod
    def _result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _load_root_of_trust() -> Any | None:
    """Load a trusted local signer/verifier provider; never generate a key."""
    provider_spec = os.environ.get("SOVEREIGN_ROOT_PROVIDER", "")
    if not provider_spec or ":" not in provider_spec:
        return None
    module_name, factory_name = provider_spec.split(":", 1)
    if not module_name or not factory_name:
        return None
    try:
        module = importlib.import_module(module_name)
        factory = getattr(module, factory_name)
        provider = factory()
        if not callable(getattr(provider, "sign", None)) or not callable(getattr(provider, "verify", None)):
            return None
        return provider
    except Exception:
        return None


def main() -> None:
    # Production MCP operations require both a verified GateOne receipt and a
    # durable SCAR ledger backed by an injected root-of-trust provider.
    owner_identity = os.environ.get("SOVEREIGN_OWNER_ID", "")
    receipt_verifier = GateOneReceiptVerifier.from_environment(
        expected_audience="sovereignty-ai-studio"
    )
    genesis_envelope_verifier = GenesisTaskEnvelopeVerifier.from_environment()
    root_provider = _load_root_of_trust()
    scar_ledger = None
    if root_provider is not None and owner_identity:
        ledger_path = Path(os.environ.get(
            "SOVEREIGN_SCAR_LEDGER_PATH",
            str(Path.home() / ".sovereignty-ai-studio" / "mcp-scar-v2-blake3.jsonl"),
        ))
        try:
            scar_ledger = DurableSCARLedger(
                "studio-mcp",
                owner_identity,
                root_provider,
                ledger_path,
            )
        except Exception:
            scar_ledger = None
    server = SovereignMCPServer(
        gate_receipt_verifier=receipt_verifier,
        genesis_envelope_verifier=genesis_envelope_verifier,
        owner_identity=owner_identity,
        scar_ledger=scar_ledger,
        require_gate_receipt=True,
        require_durable_scar=True,
    )
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("Request must be a JSON object")
            response = server.handle(request)
        except (json.JSONDecodeError, ValueError) as error:
            response = SovereignMCPServer._error(None, -32700, str(error))
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()

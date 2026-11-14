"""Strict, provider-neutral model registry contract (schema v1)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping


SCHEMA_VERSION = "1.0"
_REGISTRY_KEYS = {"schema_version", "registry_id", "generated_at", "models"}
_MODEL_KEYS = {"model_id", "family", "provider_id", "version", "status", "capabilities"}
_ALLOWED_STATUS = {"ready", "degraded", "failed"}


class RegistryValidationError(ValueError):
    """Raised when a model registry document violates schema v1."""


def _nonempty(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RegistryValidationError(f"{field} must be a non-empty string")
    if value != value.strip():
        raise RegistryValidationError(f"{field} must not contain surrounding whitespace")
    return value


def _utc_datetime(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise RegistryValidationError(f"{field} must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RegistryValidationError(f"{field} is not valid ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise RegistryValidationError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True)
class ModelAdvertisement:
    model_id: str
    family: str
    provider_id: str
    version: str | None
    version_status: str
    status: str
    capabilities: tuple[str, ...]

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ModelAdvertisement":
        if not isinstance(value, Mapping):
            raise RegistryValidationError("each model must be an object")
        unknown = set(value) - _MODEL_KEYS
        missing = _MODEL_KEYS - set(value)
        if unknown or missing:
            raise RegistryValidationError(
                f"model fields invalid; missing={sorted(missing)}, unknown={sorted(unknown)}"
            )
        model_id = _nonempty(value["model_id"], "model_id")
        family = _nonempty(value["family"], "family")
        provider_id = _nonempty(value["provider_id"], "provider_id")
        version = value["version"]
        if version is not None:
            version = _nonempty(version, "version")
        status = _nonempty(value["status"], "status")
        if status not in _ALLOWED_STATUS:
            raise RegistryValidationError("status must be ready, degraded, or failed")
        capabilities = value["capabilities"]
        if not isinstance(capabilities, list) or any(
            not isinstance(item, str) or not item or item.strip() != item
            for item in capabilities
        ):
            raise RegistryValidationError("capabilities must be an array of non-empty strings")
        if len(set(capabilities)) != len(capabilities):
            raise RegistryValidationError("capabilities must not contain duplicates")
        return cls(
            model_id=model_id,
            family=family,
            provider_id=provider_id,
            version=version,
            version_status="VERIFIED" if version is not None else "UNVERIFIED",
            status=status,
            capabilities=tuple(capabilities),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "family": self.family,
            "provider_id": self.provider_id,
            "version": self.version,
            "status": self.status,
            "capabilities": list(self.capabilities),
        }


@dataclass(frozen=True)
class ModelRegistryDocument:
    registry_id: str
    generated_at: datetime
    models: tuple[ModelAdvertisement, ...]

    @classmethod
    def parse(cls, value: Mapping[str, Any]) -> "ModelRegistryDocument":
        if not isinstance(value, Mapping):
            raise RegistryValidationError("registry document must be an object")
        unknown = set(value) - _REGISTRY_KEYS
        missing = _REGISTRY_KEYS - set(value)
        if unknown or missing:
            raise RegistryValidationError(
                f"registry fields invalid; missing={sorted(missing)}, unknown={sorted(unknown)}"
            )
        if value["schema_version"] != SCHEMA_VERSION:
            raise RegistryValidationError("unsupported registry schema_version")
        registry_id = _nonempty(value["registry_id"], "registry_id")
        generated_at = _utc_datetime(value["generated_at"], "generated_at")
        if generated_at > datetime.now(timezone.utc):
            raise RegistryValidationError("generated_at cannot be in the future")
        raw_models = value["models"]
        if not isinstance(raw_models, list) or not raw_models:
            raise RegistryValidationError("models must be a non-empty array")
        models = tuple(ModelAdvertisement.from_mapping(item) for item in raw_models)
        ids = [item.model_id for item in models]
        if len(ids) != len(set(ids)):
            raise RegistryValidationError("duplicate model_id values are forbidden")
        return cls(registry_id=registry_id, generated_at=generated_at, models=models)

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "registry_id": self.registry_id,
            "generated_at": self.generated_at.isoformat(),
            "models": [item.as_dict() for item in self.models],
        }

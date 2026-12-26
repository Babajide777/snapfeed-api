"""Contract tests: the published OpenAPI spec must describe what the API actually sends."""

from typing import Any

import pytest

from app.core.config import Settings
from app.main import create_app

ERROR_REF = "#/components/schemas/ErrorResponse"


@pytest.fixture
def spec(settings: Settings) -> dict[str, Any]:
    return create_app(settings).openapi()


def _operations(spec: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [(path, method, op) for path, ops in spec["paths"].items() for method, op in ops.items()]


def test_no_framework_default_error_schemas(spec: dict[str, Any]) -> None:
    schemas = spec["components"]["schemas"]
    assert "HTTPValidationError" not in schemas
    assert "ValidationError" not in schemas


def test_every_documented_v1_error_uses_the_envelope(spec: dict[str, Any]) -> None:
    for path, method, op in _operations(spec):
        if not path.startswith("/api/v1"):
            continue
        for code, response in op["responses"].items():
            if int(code) >= 400:
                schema = response["content"]["application/json"]["schema"]
                assert schema == {"$ref": ERROR_REF}, f"{method.upper()} {path} {code}"


@pytest.mark.parametrize(
    ("path", "method", "codes"),
    [
        (
            "/api/v1/posts",
            "post",
            {"201", "400", "401", "413", "415", "422", "500", "502", "503"},
        ),
        ("/api/v1/posts", "get", {"200", "400", "422", "500"}),
        ("/api/v1/posts/{post_id}", "get", {"200", "404", "422", "500"}),
        ("/api/v1/posts/{post_id}", "delete", {"204", "401", "403", "404", "422", "500"}),
        ("/api/v1/auth/register", "post", {"201", "409", "415", "422", "500"}),
        ("/api/v1/auth/login", "post", {"200", "401", "415", "422", "500"}),
        ("/api/v1/auth/refresh", "post", {"200", "401", "415", "422", "500"}),
        ("/api/v1/auth/logout", "post", {"204", "415", "422", "500"}),
        ("/api/v1/users/me", "get", {"200", "401", "422", "500"}),
    ],
)
def test_routes_document_their_status_codes(
    spec: dict[str, Any], path: str, method: str, codes: set[str]
) -> None:
    assert set(spec["paths"][path][method]["responses"]) == codes


def test_operation_ids_are_readable_and_unique(spec: dict[str, Any]) -> None:
    ids = [op["operationId"] for _, _, op in _operations(spec)]

    assert len(ids) == len(set(ids))
    assert "posts-create_post" in ids
    assert all("api_v1" not in op_id for op_id in ids)


def test_protected_routes_declare_bearer_security(spec: dict[str, Any]) -> None:
    schemes = spec["components"]["securitySchemes"]
    assert schemes["OAuth2PasswordBearer"]["flows"]["password"]["tokenUrl"] == (
        "/api/v1/auth/login"
    )
    protected = {
        ("/api/v1/posts", "post"),
        ("/api/v1/posts/{post_id}", "delete"),
        ("/api/v1/users/me", "get"),
    }
    for path, method, op in _operations(spec):
        assert ("security" in op) == ((path, method) in protected), f"{method} {path}"

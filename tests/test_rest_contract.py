"""Every committed client must retain every canonical method/path, including AI usage."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
from spanopticon_sdk_gen.rest_codegen import sanitize_openapi_for_generator
from spanopticon_sdk_gen.rest_contract import (
    emitted_operations,
    install_usage_compatibility,
    validate_generated_operations,
)


@pytest.mark.parametrize("language", ["python", "typescript-fetch", "kotlin", "swift5"])
def test_committed_client_retains_every_operation(language):
    document = json.loads((ROOT / "sdk/openapi/v1/openapi.json").read_text())
    directory = ROOT / "sdk/rest" / language
    validate_generated_operations(directory, language, document)
    # An operation without an operationId must still be checked.
    document["paths"]["/api/v1/ai/usage/history"]["post"] = {"tags": ["ai"]}
    with pytest.raises(ValueError, match="operation coverage mismatch"):
        validate_generated_operations(directory, language, document)


def test_tag_mapping_changes_only_generator_copy():
    document = {
        "paths": {
            "/inference": {"post": {"tags": ["AI"]}},
            "/usage": {"get": {"tags": ["ai"]}},
        },
        "tags": [{"name": "ai"}, {"name": "AI"}],
        "components": {
            "schemas": {"Record": {"properties": {"tags": {"default": ["ai"]}}}}
        },
    }
    before = deepcopy(document)
    generated = sanitize_openapi_for_generator(document)
    assert document == before
    assert generated["paths"]["/usage"]["get"]["tags"] == ["AIUsage"]
    assert generated["paths"]["/inference"]["post"]["tags"] == ["AI"]
    assert generated["tags"] == [{"name": "AIUsage"}, {"name": "AI"}]
    assert generated["components"] == document["components"]


def test_unknown_case_collision_fails_instead_of_overwriting():
    document = {
        "paths": {
            "/a": {"get": {"tags": ["Other"]}},
            "/b": {"get": {"tags": ["other"]}},
        }
    }
    with pytest.raises(ValueError, match="explicit mapping"):
        sanitize_openapi_for_generator(document)


@pytest.mark.parametrize("language", ["python", "typescript-fetch", "kotlin", "swift5"])
def test_no_usage_alias_for_specs_without_usage(tmp_path, language):
    assert install_usage_compatibility(tmp_path, language) == []


@pytest.mark.parametrize("declaration", ["let", "var"])
def test_swift_path_parameters_are_inventoried(tmp_path, declaration):
    directory = tmp_path / "OpenAPIClient/Classes/OpenAPIs/APIs"
    directory.mkdir(parents=True)
    (directory / "Example.swift").write_text(
        f'{declaration} localVariablePath = "/items/{{id}}"\n'
        'return builder.init(method: "DELETE", URLString: localVariablePath)\n'
    )
    assert emitted_operations(tmp_path, "swift5") == {("DELETE", "/items/{id}")}


def test_failed_generation_keeps_existing_client(tmp_path, monkeypatch):
    from spanopticon_sdk_gen import rest_codegen

    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"paths": {"/required": {"get": {}}}}))
    output = tmp_path / "output"
    output.mkdir()
    original = output / "keep.py"
    original.write_text("original")
    monkeypatch.setattr(
        rest_codegen, "run_openapi_generator_docker", lambda **kwargs: None
    )
    with pytest.raises(ValueError, match="operation coverage mismatch"):
        rest_codegen.generate_rest_language(
            repo_root=tmp_path,
            spec_rel=Path("spec.json"),
            out_rel=Path("output"),
            language_key="python",
        )
    assert original.read_text() == "original"


def test_successful_generation_removes_only_obsolete_managed_files(
    tmp_path, monkeypatch
):
    from spanopticon_sdk_gen import rest_codegen

    (tmp_path / "spec.json").write_text(json.dumps({"paths": {}}))
    (tmp_path / "LICENSE").write_text("unit license")
    output = tmp_path / "output"
    (output / ".openapi-generator").mkdir(parents=True)
    (output / ".openapi-generator/FILES").write_text("obsolete.py\n")
    (output / "obsolete.py").write_text("obsolete")
    (output / "custom.py").write_text("custom")

    def generate(**kwargs):
        stage = tmp_path / kwargs["output_container_path"].removeprefix("/local/")
        (stage / "openapi_client/api").mkdir(parents=True)
        (stage / ".openapi-generator").mkdir()
        (stage / ".openapi-generator/FILES").write_text("new.py\n")
        (stage / ".openapi-generator/VERSION").write_text("7.10.0")
        (stage / "new.py").write_text("new")
        (stage / "openapi_client/api_client.py").write_text(
            'from typing import Tuple, Optional, List, Dict, Union\n'
            'from openapi_client.api_response import ApiResponse, T as ApiResponseT\n'
            'response_types_map: Optional[Dict[str, ApiResponseT]]=None\n'
            ') -> ApiResponse[ApiResponseT]:\n'
            '        response_type = response_types_map.get(str(response_data.status), None)\n'
            r'JSON_SUBTYPE = r"[\w!#$&.+-^_]+"' + "\n"
        )
        (stage / "openapi_client/rest.py").write_text(
            """        self.data = None

    def read(self):
        if self.data is None:
            self.data = self.response.data
        return self.data"""
        )
        packaging = {
            "README.md": "Python 3.8+\n",
            "requirements.txt": "python_dateutil >= 2.8.2\nurllib3 >= 1.25.3, < 3.0.0\npydantic >= 2\n",
            "setup.py": (
                'PYTHON_REQUIRES = ">= 3.8"\n'
                "    install_requires=REQUIRES,\n"
                "python-dateutil >= 2.8.2\n"
                "urllib3 >= 1.25.3, < 3.0.0\n"
                "pydantic >= 2\n"
            ),
            "pyproject.toml": (
                '[tool.poetry.dependencies]\n'
                'python-dateutil = ">= 2.8.2"\n'
                'python = "^3.8"\n'
                'urllib3 = ">= 1.25.3 < 3.0.0"\n'
                'pydantic = ">= 2"\n'
                '[tool.poetry.dev-dependencies]\n'
                'mypy = ">= 1.5"\n'
                'flake8 = ">= 4.0.0"\n'
                'pytest = ">= 7.2.1"\n'
                'pytest-cov = ">= 2.8.1"\n'
                'types-python-dateutil = ">= 2.8.19.14"\n'
                'tox = ">= 3.9.0"\n'
            ),
            "test-requirements.txt": (
                "flake8 >= 4.0.0\n"
                "mypy >= 1.5\npytest >= 7.2.1\npytest-cov >= 2.8.1\n"
                "types-python-dateutil >= 2.8.19.14\ntox >= 3.9.0\n"
            ),
        }
        for name, contents in packaging.items():
            (stage / name).write_text(contents)

    monkeypatch.setattr(rest_codegen, "run_openapi_generator_docker", generate)
    rest_codegen.generate_rest_language(
        repo_root=tmp_path,
        spec_rel=Path("spec.json"),
        out_rel=Path("output"),
        language_key="python",
    )
    assert not (output / "obsolete.py").exists()
    assert (output / "custom.py").read_text() == "custom"
    assert (output / "new.py").read_text() == "new"
    assert (output / "openapi_client/api_client.py").read_text().endswith(
        r'JSON_SUBTYPE = r"[\w!#$&.+^_-]+"' + "\n"
    )
    assert 'mypy = ">=2.5.0"' in (output / "pyproject.toml").read_text()
    assert "mypy >= 2.5.0" in (output / "test-requirements.txt").read_text()
    assert "def read(self, size=-1)" in (output / "openapi_client/rest.py").read_text()
    assert "Python 3.11+" in (output / "README.md").read_text()
    assert "urllib3 >= 2.8.0" in (output / "requirements.txt").read_text()
    assert "pydantic >= 2.14.4" in (output / "requirements.txt").read_text()
    assert 'flake8 = ">=7.5.0"' in (output / "pyproject.toml").read_text()
    assert "flake8 >= 7.5.0" in (output / "test-requirements.txt").read_text()
    assert "pytest-cov >= 7.1.0" in (output / "test-requirements.txt").read_text()
    assert "types-python-dateutil >= 2.9.0.20261218" in (output / "test-requirements.txt").read_text()
    assert "python_requires=PYTHON_REQUIRES" in (output / "setup.py").read_text()
    assert 'tox = ">=4.71.1"' in (output / "pyproject.toml").read_text()
    assert "tox >= 4.71.1" in (output / "test-requirements.txt").read_text()
    assert "filelock >= 4.7.0" in (output / "test-requirements.txt").read_text()


def test_response_read_preserves_cached_body_and_supports_chunks():
    from types import SimpleNamespace

    from openapi_client.rest import RESTResponse

    response = RESTResponse(SimpleNamespace(status=200, reason="OK", data=b"abcdef"))
    assert response.read() == response.read() == b"abcdef"
    assert response.read(0) == b""
    assert response.read(2) == b"ab"
    assert response.read(1) == b"c"
    assert response.read() == b"def"
    assert response.read(1) == b""
    assert response.data == b"abcdef"

def test_response_deserialize_without_type_map_keeps_raw_body():
    from types import SimpleNamespace

    from openapi_client.api_client import ApiClient
    from openapi_client.rest import RESTResponse

    response = RESTResponse(SimpleNamespace(status=204, reason="No Content", data=b"", headers={}))
    response.read()
    result = ApiClient().response_deserialize(response)
    assert result.raw_data == b""
    assert result.data is None

"""Invoke openapi-generator (Docker) for REST client SDKs."""

from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from copy import deepcopy
from pathlib import Path
from typing import Any

from spanopticon_sdk_gen.package_metadata import (
    install_kotlin_dependency_metadata,
    install_package_metadata,
    install_python_dependency_metadata,
)
from spanopticon_sdk_gen.swift_portability import (
    install_swift_portability,
    install_swift_public_address_notes,
)
from spanopticon_sdk_gen.kotlin_auth import install_kotlin_auth
from spanopticon_sdk_gen.json_dates import install_json_dates
from spanopticon_sdk_gen.nullable_updates import install_nullable_updates
from spanopticon_sdk_gen.rest_contract import (
    install_usage_compatibility,
    map_codegen_tags,
    validate_generated_operations,
)

DEFAULT_IMAGE = "openapitools/openapi-generator-cli@sha256:f2054a5a7908ad81017d0f0839514ba5eab06ae628914ff71554d46fac1bcf7a"
CODEGEN_SPEC_REL = Path(".cache/sdk-gen/openapi.codegen.json")


def _is_null_schema(schema: Any) -> bool:
    return isinstance(schema, dict) and schema.get("type") == "null"


def sanitize_openapi_for_generator(doc: dict[str, Any]) -> dict[str, Any]:
    """Rewrite OAS 3.1 null unions so openapi-generator (esp. Python) can emit models.

    FastAPI emits ``anyOf: [T, {type: null}]``. Generator 7.10+ still crashes on
    those as ``any_of_1`` / ``openApiType=null``. Convert to ``nullable: true``.
    """

    def rewrite(obj: Any) -> Any:
        if isinstance(obj, list):
            return [rewrite(x) for x in obj]
        if not isinstance(obj, dict):
            return obj
        obj = {k: rewrite(v) for k, v in obj.items()}
        anyof = obj.get("anyOf")
        if isinstance(anyof, list):
            nulls = [x for x in anyof if _is_null_schema(x)]
            others = [x for x in anyof if not _is_null_schema(x)]
            if nulls and others:
                extras = {k: v for k, v in obj.items() if k != "anyOf"}
                extras["nullable"] = True
                if len(others) == 1 and isinstance(others[0], dict):
                    other = others[0]
                    if "$ref" in other:
                        merged = dict(extras)
                        merged["allOf"] = [{"$ref": other["$ref"]}]
                        for key in ("description", "title"):
                            if key in other:
                                merged.setdefault(key, other[key])
                        return merged
                    return {**other, **extras}
                extras["anyOf"] = others
                return extras
        t = obj.get("type")
        if isinstance(t, list) and "null" in t:
            non_null = [x for x in t if x != "null"]
            if len(non_null) == 1:
                obj["type"] = non_null[0]
            elif non_null:
                obj["type"] = non_null
            else:
                obj.pop("type", None)
            obj["nullable"] = True
        return obj

    result = rewrite(deepcopy(doc))
    # The rewritten nullable form is OAS 3.0; retaining 3.1 makes the generator
    # ignore nullable and misread closed object schemas as additional-property maps.
    result["openapi"] = "3.0.3"
    # Preserve the already-published inline error-location model name across dialects.
    schemas = result.get("components", {}).get("schemas", {})
    location = schemas.get("ValidationError", {}).get("properties", {}).get("loc", {}).get("items")
    if location is not None:
        schemas["ValidationErrorLocInner"] = deepcopy(location)
        for schema in list(schemas.values()):
            loc = schema.get("properties", {}).get("loc", {})
            if loc.get("items") == location:
                loc["items"] = {"$ref": "#/components/schemas/ValidationErrorLocInner"}
    # FastAPI uses OAS 3.1 contentMediaType for UploadFile. Generator 7.10
    # needs the OAS 3.0 binary format to put it in the multipart files map.
    # Inline a private copy so a shared JSON schema retains its semantics.
    def multipart_schema(schema: dict[str, Any]) -> dict[str, Any]:
        if "$ref" in schema:
            ref = schema["$ref"]
            if not ref.startswith("#/components/schemas/"):
                raise ValueError(f"Unsupported multipart schema reference: {ref}")
            name = ref.rsplit("/", 1)[1].replace("~1", "/").replace("~0", "~")
            schema = deepcopy(result["components"]["schemas"][name])
        else:
            schema = deepcopy(schema)
        for field in schema.get("properties", {}).values():
            if (field.get("type") == "string"
                    and field.get("contentMediaType") == "application/octet-stream"
                    and not field.get("contentEncoding")):
                field["format"] = "binary"
        return schema

    for path in result.get("paths", {}).values():
        for operation in path.values():
            if not isinstance(operation, dict):
                continue
            multipart = operation.get("requestBody", {}).get("content", {}).get("multipart/form-data")
            if multipart and "schema" in multipart:
                multipart["schema"] = multipart_schema(multipart["schema"])
    return map_codegen_tags(result)


def write_codegen_openapi(repo_root: Path, spec_rel: Path) -> Path:
    """Write a generator-safe copy of the committed spec (not for console/SDK source)."""
    src = repo_root / spec_rel
    raw = json.loads(src.read_text(encoding="utf-8"))
    out = repo_root / CODEGEN_SPEC_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(sanitize_openapi_for_generator(raw), indent=2) + "\n",
        encoding="utf-8",
    )
    return CODEGEN_SPEC_REL


def _repo_mount_args(repo_root: Path) -> list[str]:
    return ["-v", f"{repo_root.resolve()}:/local"]


def run_openapi_generator_docker(
    *,
    repo_root: Path,
    spec_container_path: str,
    generator: str,
    output_container_path: str,
    additional_properties: Sequence[str] | None = None,
    docker_bin: str = "docker",
    image: str = DEFAULT_IMAGE,
    extra_args: Sequence[str] | None = None,
) -> None:
    """Run ``openapi-generator-cli generate`` inside Docker.

    Paths are under ``/local`` inside the container (repo mounted at ``/local``).
    """
    cmd: list[str] = [
        docker_bin,
        "run",
        "--rm",
        # Use only local image; run_all.sh pulls explicitly (avoids duplicate registry hits).
        "--pull=never",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        *_repo_mount_args(repo_root),
        image,
        "generate",
        "-i",
        spec_container_path,
        "-g",
        generator,
        "-o",
        output_container_path,
        "--skip-validate-spec",
    ]
    if additional_properties:
        cmd.append(f"--additional-properties={','.join(additional_properties)}")
    if extra_args:
        cmd.extend(extra_args)
    subprocess.check_call(cmd, cwd=repo_root, env={**os.environ})


REST_PRESETS: dict[str, tuple[str, list[str]]] = {
    "typescript-fetch": (
        "typescript-fetch",
        [
            "supportsES6=true",
            "typescriptThreePlus=true",
            "withInterfaces=true",
        ],
    ),
    "python": (
        "python",
        [
            "library=urllib3",
            "recursionLimit=200",
        ],
    ),
    "kotlin": (
        "kotlin",
        [
            "library=jvm-retrofit2",
            "serializationLibrary=jackson",
            "useCoroutines=true",
        ],
    ),
    "swift5": (
        "swift5",
        [
            "responseAs=AsyncAwait",
            "objcCompatible=false",
            "readonlyProperties=true",
        ],
    ),
}


def _normalize_python_model_metadata(root: Path) -> list[str]:
    changed = []
    for path in sorted((root / "openapi_client/models").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "__properties: ClassVar[" in text:
            if "cls.__properties" in text:
                text = text.replace("__properties", "_properties")
            else:
                text = re.sub(r"^    __properties: ClassVar\[.*\n", "", text, flags=re.MULTILINE)
            path.write_text(text, encoding="utf-8")
            changed.append(path.relative_to(root).as_posix())
    return changed


def _normalize_python_decimal_pattern(root: Path) -> list[str]:
    path = root / "openapi_client/models/inference_response.py"
    if not path.exists():
        return []
    original = r"^(?!^[-+.]*$)[+-]?0*\d*\.?\d*$"
    decimal = r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$"
    text = path.read_text(encoding="utf-8")
    if original not in text:
        return []
    path.write_text(text.replace(original, decimal), encoding="utf-8")
    return [path.relative_to(root).as_posix()]


def _fix_python_json_subtype(root: Path) -> list[str]:
    """Keep the literal subtype hyphen from introducing a regex range."""
    path = root / "openapi_client/api_client.py"
    text = path.read_text(encoding="utf-8")
    original = r"[\w!#$&.+-^_]+"
    if text.count(original) != 1:
        raise ValueError("Unexpected generated Python JSON subtype pattern")
    path.write_text(text.replace(original, r"[\w!#$&.+^_-]+"), encoding="utf-8")
    return [path.relative_to(root).as_posix()]


def _fix_python_response_read(root: Path) -> list[str]:
    """Match IOBase.read while retaining the generated client's full body cache."""
    path = root / "openapi_client/rest.py"
    text = path.read_text(encoding="utf-8")
    original = """        self.data = None

    def read(self):
        if self.data is None:
            self.data = self.response.data
        return self.data"""
    replacement = """        self.data: bytes | None = None
        self._stream: io.BytesIO | None = None

    def read(self, size=-1):
        if self.data is None:
            self.data = self.response.data
        if self._stream is None:
            # Preserve repeated full reads until a caller starts reading chunks.
            if size is None or size < 0:
                return self.data
            self._stream = io.BytesIO(self.data or b"")
        return self._stream.read(size)"""
    if text.count(original) != 1:
        raise ValueError("Unexpected generated Python RESTResponse.read implementation")
    path.write_text(text.replace(original, replacement), encoding="utf-8")

    # Response maps contain model names, not instances of the decoded model.
    client = root / "openapi_client/api_client.py"
    text = client.read_text(encoding="utf-8")
    for before, after in (
        ('from typing import Tuple, Optional, List, Dict, Union', 'from typing import Any, Tuple, Optional, List, Dict, Union'),
        ('from openapi_client.api_response import ApiResponse, T as ApiResponseT', 'from openapi_client.api_response import ApiResponse'),
        ('response_types_map: Optional[Dict[str, ApiResponseT]]=None', 'response_types_map: Optional[Dict[str, Optional[str]]] = None'),
        (') -> ApiResponse[ApiResponseT]:', ') -> ApiResponse[Any]:'),
        ('        response_type = response_types_map.get(str(response_data.status), None)', '        if response_types_map is None:\n            response_types_map = {}\n        response_type = response_types_map.get(str(response_data.status), None)'),
    ):
        if text.count(before) != 1:
            raise ValueError(f"Unexpected Python response metadata: {before}")
        text = text.replace(before, after)
    client.write_text(text, encoding="utf-8")
    return [path.relative_to(root).as_posix()]


def generate_rest_language(
    *,
    repo_root: Path,
    spec_rel: Path,
    out_rel: Path,
    language_key: str,
    docker_bin: str = "docker",
    image: str = DEFAULT_IMAGE,
) -> None:
    if language_key not in REST_PRESETS:
        raise ValueError(
            f"unknown language {language_key!r}; choose from {sorted(REST_PRESETS)}"
        )
    gen, props = REST_PRESETS[language_key]
    props = [*props, "hideGenerationTimestamp=true"]
    spec_in = "/local/" + spec_rel.as_posix()
    # Validate a clean generation before replacing any committed artifacts.
    cache = repo_root / ".cache/sdk-gen"
    cache.mkdir(parents=True, exist_ok=True)
    document = json.loads((repo_root / spec_rel).read_text())
    with tempfile.TemporaryDirectory(prefix="rest-", dir=cache) as directory:
        stage = Path(directory)
        run_openapi_generator_docker(
            repo_root=repo_root,
            spec_container_path=spec_in,
            generator=gen,
            output_container_path="/local/" + stage.relative_to(repo_root).as_posix(),
            additional_properties=props,
            docker_bin=docker_bin,
            image=image,
        )
        validate_generated_operations(stage, language_key, document)
        aliases = install_usage_compatibility(stage, language_key)
        if language_key == "kotlin":
            aliases += install_kotlin_auth(stage)
            aliases += install_kotlin_dependency_metadata(stage, repo_root / "sdk/rest/kotlin")
        if language_key == "swift5":
            aliases += install_swift_portability(stage)
            aliases += install_swift_public_address_notes(stage)
        if language_key == "python":
            aliases += install_python_dependency_metadata(stage)
            aliases += _normalize_python_model_metadata(stage)
            aliases += _normalize_python_decimal_pattern(stage)
            aliases += _fix_python_json_subtype(stage)
            aliases += _fix_python_response_read(stage)
            aliases += install_json_dates(stage)
            aliases += install_nullable_updates(stage, document)
        aliases += install_package_metadata(stage, repo_root / "LICENSE")
        manifest = stage / ".openapi-generator/FILES"
        generated = (
            set(manifest.read_text().splitlines())
            | set(aliases)
            | {".openapi-generator/FILES", ".openapi-generator/VERSION"}
        )
        for name in generated:
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("Generator manifest contains an unsafe path")
        manifest.write_text(
            "\n".join(
                sorted(
                    generated
                    - {".openapi-generator/FILES", ".openapi-generator/VERSION"}
                )
            )
            + "\n"
        )
        output = repo_root / out_rel
        old_manifest = output / ".openapi-generator/FILES"
        old = (
            set(old_manifest.read_text().splitlines())
            if old_manifest.exists()
            else set()
        )
        for name in old - generated:
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Existing generator manifest contains an unsafe path")
            target = output / relative
            if target.is_file():
                target.unlink()
        for source in stage.rglob("*"):
            if source.is_file():
                target = output / source.relative_to(stage)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)


def main_preset_list() -> None:
    print(" ".join(sorted(REST_PRESETS.keys())))


if __name__ == "__main__":
    main_preset_list()
    sys.exit(0)

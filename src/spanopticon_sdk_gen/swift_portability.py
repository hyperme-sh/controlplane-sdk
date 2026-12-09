"""Keep the generated URLSession transport buildable with Linux Foundation."""
from pathlib import Path
import re


def _replace_known(text: str, old: str, new: str) -> str:
    if text.count(new) == 1 and old not in text:
        return text
    if text.count(old) != 1 or new in text:
        raise ValueError('Unexpected Swift generator template; review portability transform')
    return text.replace(old, new)


def install_swift_portability(root: Path) -> list[str]:
    name = 'OpenAPIClient/Classes/OpenAPIs/URLSessionImplementations.swift'
    path = root / name
    text = _replace_known(
        path.read_text(),
        'import Foundation\n#if !os(macOS)\nimport MobileCoreServices\n#endif',
        'import Foundation\n#if canImport(FoundationNetworking)\n'
        'import FoundationNetworking\n#endif\n'
        '#if canImport(MobileCoreServices)\nimport MobileCoreServices\n'
        '#elseif canImport(CoreServices)\nimport CoreServices\n#endif',
    )
    old = '''            if let uti = UTTypeCreatePreferredIdentifierForTag(kUTTagClassFilenameExtension, pathExtension as NSString, nil)?.takeRetainedValue(),
                    let mimetype = UTTypeCopyPreferredTagWithClass(uti, kUTTagClassMIMEType)?.takeRetainedValue() {
                return mimetype as String
            }'''
    new = ('            #if canImport(MobileCoreServices) || canImport(CoreServices)\n'
           + old + '\n            #endif')
    # Here the old block is deliberately contained within the corrected block.
    if text.count(new) == 1:
        if text.count(old) != 1:
            raise ValueError('Unexpected Swift MIME template')
    elif text.count(old) == 1:
        text = text.replace(old, new)
    else:
        raise ValueError('Unexpected Swift MIME template')
    validation_name = 'OpenAPIClient/Classes/OpenAPIs/Validation.swift'
    validation = root / validation_name
    source = validation.read_text()
    declarations = re.findall(r'public struct (?:Schema)?ValidationError<T: Error & Hashable>: Error', source)
    if len(declarations) != 1:
        raise ValueError('Unexpected Swift validation template')
    source = re.sub(r'\bValidationError\b', 'SchemaValidationError', source)
    path.write_text(text)
    validation.write_text(source)
    return [name, validation_name]


_PUBLIC_ADDRESS_DEFAULT = re.compile(
    r'^\s+public private\(set\) var (?P<name>\w+): String\? = "0x[0-9a-fA-F]{40}"$'
)
_PUBLIC_ADDRESS_NOTE = (
    '  // NOSONAR: public token contract address from the OpenAPI schema, not a secret'
)


def install_swift_public_address_notes(root: Path) -> list[str]:
    """Mark schema-default public contract addresses so secret scanners skip them."""
    models = root / 'OpenAPIClient/Classes/OpenAPIs/Models'
    changed = []
    for path in sorted(models.glob('*.swift')) if models.is_dir() else []:
        lines = path.read_text().split('\n')
        updated = [
            line + _PUBLIC_ADDRESS_NOTE
            if (match := _PUBLIC_ADDRESS_DEFAULT.fullmatch(line))
            and re.search(r'[Tt]oken', match['name']) else line
            for line in lines
        ]
        if updated != lines:
            path.write_text('\n'.join(updated))
            changed.append(path.relative_to(root).as_posix())
    return changed

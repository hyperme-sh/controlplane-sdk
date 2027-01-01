"""Apply repository ownership metadata without changing package names or versions."""
from pathlib import Path
from shutil import copyfile

NOTICE = '''> Generated source tree; not a separately published package. Recorded template
> names and versions are retained. See the repository root for supported consumers
> and the `controlplane-sdk` Python distribution. This directory grants no release authority.

'''


def install_package_metadata(root: Path, license_source: Path) -> list[str]:
    changed = []
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        try:
            original = path.read_text()
        except UnicodeDecodeError:
            continue
        updated = original.replace('GIT_USER_ID', 'hyperme-sh').replace('GIT_REPO_ID', 'controlplane-sdk')
        if path.name == 'pyproject.toml':
            updated = updated.replace('license = "NoLicense"', 'license = "Apache-2.0"')
        if updated != original:
            path.write_text(updated)
            changed.append(path.relative_to(root).as_posix())
    readme = root / 'README.md'
    text = readme.read_text() if readme.exists() else '# Generated REST client\n'
    if not text.startswith(NOTICE):
        readme.write_text(NOTICE + text)
    (root / 'LICENSE').write_bytes(license_source.read_bytes())
    return changed + ['README.md', 'LICENSE']


def install_python_dependency_metadata(root: Path) -> list[str]:
    """Enforce patched dependency floors in the generated Python package."""
    changes = {
        'README.md': [('Python 3.8+', 'Python 3.11+')],
        'requirements.txt': [
            ('python_dateutil >= 2.8.2', 'python_dateutil >= 4.0.0'),
            ('urllib3 >= 1.25.3, < 3.0.0', 'urllib3 >= 2.8.0, < 3.0.0'),
            ('pydantic >= 2', 'pydantic >= 2.14.4'),
        ],
        'setup.py': [
            ('python-dateutil >= 2.8.2', 'python-dateutil >= 4.0.0'),
            ('PYTHON_REQUIRES = ">= 3.8"', 'PYTHON_REQUIRES = ">= 3.11"'),
            ('urllib3 >= 1.25.3, < 3.0.0', 'urllib3 >= 2.8.0, < 3.0.0'),
            ('pydantic >= 2', 'pydantic >= 2.14.4'),
            ('    install_requires=REQUIRES,', '    python_requires=PYTHON_REQUIRES,\n    install_requires=REQUIRES,'),
        ],
        'pyproject.toml': [
            ('python-dateutil = ">= 2.8.2"', 'python-dateutil = ">=4.0.0"'),
            ('mypy = ">= 1.5"', 'mypy = ">=2.4.1"'),
            ('python = "^3.8"', 'python = "^3.11"'),
            ('urllib3 = ">= 1.25.3 < 3.0.0"', 'urllib3 = ">= 2.8.0 < 3.0.0"'),
            ('pydantic = ">= 2"', 'pydantic = ">= 2.14.4"'),
            ('flake8 = ">= 4.0.0"', 'flake8 = ">=7.5.0"'),
            ('pytest = ">= 7.2.1"', 'pytest = ">= 9.0.3"'),
            ('pytest-cov = ">= 2.8.1"', 'pytest-cov = ">= 7.1.0"'),
            ('types-python-dateutil = ">= 2.8.19.14"', 'types-python-dateutil = ">= 2.9.0.20261218"'),
            ('tox = ">= 3.9.0"', 'tox = ">=4.67.21"\nfilelock = ">= 4.7.0"\nvirtualenv = ">= 21.19.0"'),
        ],
        'test-requirements.txt': [
            ('mypy >= 1.5', 'mypy >= 2.4.1'),
            ('flake8 >= 4.0.0', 'flake8 >= 7.5.0'),
            ('pytest >= 7.2.1', 'pytest >= 9.0.3'),
            ('pytest-cov >= 2.8.1', 'pytest-cov >= 7.1.0'),
            ('types-python-dateutil >= 2.8.19.14', 'types-python-dateutil >= 2.9.0.20261218'),
            ('tox >= 3.9.0', 'tox >= 4.67.21\nfilelock >= 4.7.0\nvirtualenv >= 21.19.0'),
        ],
    }
    for filename, replacements in changes.items():
        path = root / filename
        text = path.read_text(encoding='utf-8')
        for original, replacement in replacements:
            if text.count(original) != 1:
                raise ValueError(f'Unexpected Python generator metadata in {filename}: {original!r}')
            text = text.replace(original, replacement)
        path.write_text(text, encoding='utf-8')
    return list(changes)



def install_kotlin_dependency_metadata(root: Path, lock_source: Path) -> list[str]:
    """Apply the tested Kotlin dependency declarations and Gradle locks."""
    path = root / 'build.gradle'
    text = path.read_text(encoding='utf-8')
    replacements = (
        ("gradleVersion = '8.7'", "gradleVersion = '9.9.4'", 1),
        ("buildscript {\n", "buildscript {\n    configurations.classpath { resolutionStrategy.activateDependencyLocking() }\n", 1),
        (
            "apply plugin: 'com.diffplug.spotless'\n",
            "apply plugin: 'com.diffplug.spotless'\n\ndependencyLocking { lockAllConfigurations() }\n",
            1,
        ),
        ("ext.kotlin_version = '1.9.23'", "ext.kotlin_version = '2.4.21'", 1),
        ('ext.spotless_version = "6.25.0"', 'ext.spotless_version = "8.12.0"', 1),
        ("ext.retrofitVersion = '2.10.0'", "ext.retrofitVersion = '3.0.0'", 1),
        ('com.squareup.okhttp3:logging-interceptor:4.12.0', 'com.squareup.okhttp3:logging-interceptor:5.5.1', 1),
        ('kotlinx-coroutines-core:1.8.0', 'kotlinx-coroutines-core:1.11.0', 1),
        ('jackson-module-kotlin:2.17.1', 'jackson-module-kotlin:2.23.1', 1),
        ('jackson-datatype-jsr310:2.17.1', 'jackson-datatype-jsr310:2.23.1', 1),
        ('maven { url "https://repo1.maven.org/maven2" }', 'mavenCentral()', 2),
    )
    for original, replacement, count in replacements:
        if text.count(original) != count:
            raise ValueError(f'Unexpected Kotlin generator metadata in {path.name}: {original!r}')
        text = text.replace(original, replacement)
    path.write_text(text, encoding='utf-8')
    lockfiles = ["buildscript-gradle.lockfile", "gradle.lockfile"]
    # Dependabot owns the wrapper alongside the Gradle locks. Preserve it
    # when OpenAPI Generator stages its bundled older wrapper.
    wrapper = ["gradlew", "gradlew.bat", "gradle/wrapper/gradle-wrapper.jar",
               "gradle/wrapper/gradle-wrapper.properties"]
    for name in wrapper:
        copyfile(lock_source / name, root / name)
    for name in lockfiles:
        copyfile(lock_source / name, root / name)
    return [path.name, *lockfiles, *wrapper]

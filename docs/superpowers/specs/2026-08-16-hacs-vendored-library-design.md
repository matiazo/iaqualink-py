# HACS Integration with a Vendored iaqualink Library

## Goal

Maintain two independent source repositories:

- `iaqualink-py`, an independently installable Python library containing the
  protocol and device implementations.
- A Home Assistant custom integration distributed through HACS.

Each HACS release must contain the exact library revision it was tested
against. Home Assistant must not resolve or import a globally installed
`iaqualink` distribution at runtime.

## Motivation

The current custom integration pins a Git revision in `manifest.json`, but the
running Home Assistant container retained an older `iaqualink 0.6.0`
installation. That package did not parse the `icl_info_list` returned by the
live API, so the ICL light zone was ignored even though the custom component
expected RGBW light support.

The new design makes the component and library an atomic HACS artifact. A
container rebuild, dependency cache, or preinstalled Home Assistant package
cannot silently select a different library implementation.

## Repository Boundaries

### Library repository

The library repository remains the source of truth for:

- Authentication and HTTP behavior.
- Protocol parsing.
- System and device models.
- ICL zone discovery and control.
- Standalone library tests and releases.

The library continues to be installable outside Home Assistant.

### Integration repository

The integration repository owns:

- Home Assistant config entries and setup.
- Entity adapters and platform behavior.
- HACS metadata and releases.
- The lock file selecting one library revision.
- The release workflow that vendors the selected library.
- Home Assistant compatibility and integration tests.

Generated vendored source is not committed. The repository uses HACS
`zip_release` distribution, and every GitHub release attaches the complete
generated component archive. The lock file and release workflow are
authoritative.

## Vendored Package Layout

The HACS artifact uses this structure:

```text
custom_components/
  iaqualink/
    __init__.py
    manifest.json
    light.py
    ...
    vendor/
      __init__.py
      iaqualink/
        __init__.py
        client.py
        ...
```

Integration code imports the library only through the component namespace,
for example:

```python
from .vendor.iaqualink.client import AqualinkClient
```

The library must use relative imports for its own modules. This allows the same
source tree to work as both top-level `iaqualink` and nested
`custom_components.iaqualink.vendor.iaqualink`. The release workflow rejects
remaining absolute internal imports.

`manifest.json` does not declare the global `iaqualink` distribution as a
requirement. Dependencies already managed by Home Assistant, such as `httpx`,
are not vendored or upgraded by the integration.

## Version Lock

The integration repository stores a machine-readable lock containing:

- Library release version.
- Immutable Git commit SHA.
- Expected source-tree checksum.

The integration version and library version are independent. An integration
release can update Home Assistant adapters without changing the library, while
a library update requires a new integration release to reach HACS users.

## Release Flow

1. Tag and validate the desired `iaqualink-py` release.
2. Update the integration lock to its immutable commit.
3. The integration workflow checks out that commit.
4. The workflow verifies the version and source checksum.
5. It copies `src/iaqualink` and the applicable license into `vendor/`.
6. It verifies that generated content matches the lock and contains no
   unsupported absolute internal imports.
7. It builds and tests the exact HACS artifact.
8. It publishes a versioned integration release.

HACS upgrades and rollbacks replace the integration and library together.

## Runtime Behavior

The custom integration shadows Home Assistant's built-in integration for the
same domain. All component adapters use the vendored library namespace.

Diagnostics report:

- Custom integration version.
- Vendored library version.
- Vendored library commit.

Diagnostics must not expose credentials, session identifiers, tokens, or raw
authentication responses.

## Failure Handling

Release creation fails when:

- The selected tag or commit does not exist.
- The source checksum differs from the lock.
- The library version differs from the lock.
- Generated vendored content is stale or dirty.
- The vendored package contains absolute internal imports.
- The artifact has dependency conflicts with a supported Home Assistant
  version.
- Component or library tests fail.

Runtime errors use Home Assistant's config-entry and coordinator patterns.
Library transport and service exceptions are translated into unavailable or
retrying coordinator states rather than stopping periodic updates.

## Testing

### Library CI

- Run the standalone library test suite.
- Build and install its wheel in a clean environment.
- Verify public imports and package metadata.

### Integration CI

- Generate the vendored package from the lock.
- Verify the generated tree is reproducible from the lock.
- Import the complete component artifact in each supported Home Assistant
  version.
- Run config-entry and entity-platform tests against the vendored library.
- Verify an `icl_info_list` response creates the expected ICL light entity.
- Verify RGBW, effects, brightness, on/off, and refresh behavior.
- Verify diagnostics identify the vendored revision without sensitive data.

## Deployment and Rollback

Deployment to `dell7050` uses a tagged HACS release, not an in-container
`pip install`. After Home Assistant restarts or reloads the config entry:

1. Confirm the custom integration and vendored library versions.
2. Perform a read-only refresh.
3. Confirm the ICL zone is discovered as the Pool lights entity.
4. Only then test a light command.

Rollback selects the previous HACS release. Because the artifact includes both
layers, rollback restores a known component/library pair without changing the
container's global Python packages.

## Non-Goals

- Vendoring Home Assistant's own dependencies.
- Modifying packages inside a running Home Assistant container.
- Replacing the independent `iaqualink-py` release process.
- Automatically deploying untagged library branches to production.

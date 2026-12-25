# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The image is built from Wolfi packages. It has no shell and no package manager, and the application files are read-only for the runtime user.

### Security

- The image scan needs no waiver. The packages behind eleven expired waivers are gone.
- `pillow` and `pypdfium2` are no longer installed. The engine did not use them.

## [0.1.0] - 2026-12-11

### Added

- Ledger HTTP API. An imported line stays staged until a person confirms it.
- Container image on GHCR. A `v*` tag publishes it. The process listens on port 8080 and does not register a line.
- OpenAPI document attached to the GitHub Release.

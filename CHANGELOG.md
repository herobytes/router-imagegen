# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.5.0] - 2026-12-18

### Changed

- Removed all model-name-based validation. Size, quality (`xhigh`/`max`), and
  `input_fidelity` are no longer restricted by hardcoded GPT Image versions, so
  any configured model (for example GPT Image 2.6) is used as-is and the
  provider decides which options it supports. Size is still checked for
  `auto` or `WIDTHxHEIGHT` syntax.

## [0.4.0] - 2026-09-09

### Added

- Added local `auto`, `speed`, and `precision` model profiles. Automatic
  generation defaults to GPT Image 2.5 Flare and editing defaults to GPT Image
  2.5 Sunburst, while explicit model and `ROUTER_IMAGE_MODEL` pins take priority.
- Added `xhigh` and `max` quality support for GPT Image 2.5 models.
- Added cross-platform `install` and `uninstall` commands for configuring the
  Codex MCP, skill link, and selected image model without changing provider
  credentials.

### Fixed

- Use the Python 3.10 `tomli` compatibility dependency in installer tests
  instead of importing the Python 3.11-only `tomllib` module unconditionally.

### Changed

- Prompts now pass through unchanged by default except for surrounding
  whitespace. Structured augmentation requires explicit CLI fields or
  `--augment`, and `--no-augment` remains as a force-pass-through override.
- Changed the default edit quality from `medium` to `high`; generation remains
  `medium`, and explicit quality values continue to take priority.
- Removed the `moderation` option from the skill, MCP tools, CLI, batch jobs,
  and Python request client. Router ImageGen no longer selects or sends a
  provider moderation mode; provider and host policies remain authoritative.

### Documentation

- Reorganized the README around user-level Codex configuration, MCP setup, and
  disabling the bundled image generation skill.

## [0.3.0] - 2026-08-15

### Added

- Open-source contribution, security, licensing, and continuous-integration
  project files.

### Changed

- Renamed the project and its user-facing commands to router-imagegen.
- Resolve image API configuration from the provider selected in the base Codex
  user configuration instead of assuming a specific provider.
- Accept provider-specific image model names and PNG masks for PNG, JPEG, or
  WebP edit targets.

### Security

- Require an explicit provider selection, reject header-unsafe bearer tokens,
  and suppress credential-bearing transport exception chains.

## [0.2.0] - 2026-08-15

### Changed

- Read image API credentials from Codex configuration.

## [0.1.0] - 2026-08-15

### Added

- Initial skill, command-line interface, and MCP server implementation for
  image generation and editing.

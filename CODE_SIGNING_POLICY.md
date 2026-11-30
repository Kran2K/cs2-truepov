# Code Signing Policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

## Status

Code signing integration with SignPath Foundation is currently in preparation / pending approval.

## Signing Scope

- **Signed artifacts:** `TruePOV.exe` and `tools/c4_extractor.exe` included in official release builds (`refs/tags/v*`).
- **Excluded artifacts:** Local development builds, unmerged pull requests, and bundled third-party libraries/runtimes (which retain their upstream signatures or state).

## Source and Build Provenance

All signed release binaries are built exclusively from this public GitHub repository (`Kran2K/cs2-truepov`) using automated GitHub-hosted runners via [`.github/workflows/release.yml`](.github/workflows/release.yml).

## Team Roles

- **Authors / Committers:** `Kran2K`
- **Reviewers:** `Kran2K`
- **Signing Approvers:** `Kran2K` (GitHub account secured with 2FA)

## Security and Privacy

TruePOV is an offline `.dem` demo parser and external overlay that synchronizes with CS2 through Valve's official Game State Integration (GSI) and `-netconport`. It does not read game memory, modify game files, inject DLLs, or collect user telemetry.

Private signing keys are never downloaded or stored by project maintainers; all signing operations occur within SignPath's Hardware Security Module (HSM).

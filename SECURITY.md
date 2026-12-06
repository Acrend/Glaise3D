# Security policy

## Supported versions

Glaise3D is at the release-candidate stage. Only the latest release receives fixes.

| Version | Supported |
| --- | --- |
| the latest release | yes |
| older | no |

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private reporting instead: open the **Security** tab of this repository and choose
**Report a vulnerability**. Describe what you found, how to reproduce it and what an attacker gains.
You will get an answer from a maintainer, usually within a week. This is a small volunteer project:
there is no bounty, but reporters are credited in the release notes unless they prefer otherwise.

## What to keep in mind

- Glaise3D is designed to run on your own machine and to listen on `localhost`. Opening it to
  another machine needs an access token (`GLAISE_ACCESS_TOKEN`), and plain HTTP is not
  encrypted: beyond a home network you trust, put a VPN or a reverse proxy with TLS in front.
  See the [remote access guide](docs/src/content/docs/guide/remote-access.md).
- The application downloads model weights published by third parties. Glaise3D prefers the
  `safetensors` format, which cannot carry executable code, but some upstream projects still ship
  pickled checkpoints. Only install models from publishers you trust.
- Reports about the third-party models and tools themselves belong to their own projects.

## Automated checks

`task security` runs on every pull request, on `main` and once a week (workflow `Security`):

| Check | Tool | Report in `data/security/` |
| --- | --- | --- |
| Secrets in the whole git history | gitleaks | `gitleaks.json` |
| Known vulnerabilities of the locked dependencies (Cargo, npm, uv) | trivy | `audit.txt`, `audit.sarif` |
| Risky settings in the Dockerfiles and Compose files | trivy | the same files |
| Software bill of materials (CycloneDX) | trivy | `sbom.cdx.json` |

Workflows are also audited by zizmor in `task lint`, and Dependabot proposes updates.

These checks report and do not fail a build yet: the first run (6 December 2026) listed about
a hundred known vulnerabilities, nearly all in the Python libraries of the model workers
(PyTorch, Transformers, Pillow), whose versions are pinned by the models they run. Which
findings must block a merge will be decided once they have been read one by one. A finding of
gitleaks that is not a secret is recorded in `.gitleaksignore` with a word on why.

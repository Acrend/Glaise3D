# Security policy

## Supported versions

Glaise3D is in pre-alpha. Only the latest release receives fixes. This table will grow once
`v1.0.0` is out.

| Version | Supported |
| --- | --- |
| latest `0.x` | yes |
| older | no |

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private reporting instead: open the **Security** tab of this repository and choose
**Report a vulnerability**. Describe what you found, how to reproduce it and what an attacker gains.
You will get an answer from a maintainer, usually within a week. This is a small volunteer project:
there is no bounty, but reporters are credited in the release notes unless they prefer otherwise.

## What to keep in mind

- Glaise3D is designed to run on your own machine and to listen on `localhost`. Exposing it to a
  network you do not control is outside the default setup and needs an authenticating proxy in front.
- The application downloads model weights published by third parties. Glaise3D prefers the
  `safetensors` format, which cannot carry executable code, but some upstream projects still ship
  pickled checkpoints. Only install models from publishers you trust.
- Reports about the third-party models and tools themselves belong to their own projects.

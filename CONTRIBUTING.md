# Contributing to Glaise3D

Thank you for looking into Glaise3D. The project is at its walking skeleton: the control plane,
the interface and a simulated worker run end to end, and the real model workers are still to be
ported. The most useful contributions right now are reviews of the
[decision records](docs/src/content/docs/decisions/index.md), of the
[target architecture](docs/src/content/docs/architecture/overview.md) and of the
[worker protocol](docs/src/content/docs/architecture/protocol.md).

Une version française de la présentation du projet se trouve dans [README.fr.md](README.fr.md).
Les contributions (code, commits, tickets) se font en anglais.

## Ground rules

- **English** for code, comments, commits, issues and documentation.
- **One logical change per pull request.** Small pull requests get reviewed; large ones wait.
- **Decisions are recorded.** A change with lasting consequences comes with an ADR in
  `docs/src/content/docs/decisions/`. See
  [how decisions are made](docs/src/content/docs/decisions/0001-record-architecture-decisions.md).
- **Humans and AI agents follow the same rules.** They are written once, in [AGENTS.md](AGENTS.md).
  If an agent helped you, you remain the author and you answer for the change.

## Workflow

1. Open or pick an issue, so the work is visible before it is written.
2. Create a branch from `main`: `feat/model-viewer`, `fix/queue-order`, `docs/hardware-tiers`.
3. Run `task ci` locally. CI runs the same tasks.
4. Open a pull request whose **title is a Conventional Commit** (see below) and fill in the template.
5. A maintainer reviews. When checks are green the pull request is **squash-merged**: its title
   becomes the commit on `main`.

`main` is always releasable. Nobody pushes to it directly.

## Pull-request titles

Titles follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/):

```text
<type>(<optional scope>): <subject>
```

| Type | Use it for | Appears in release notes | Version effect before 1.0 |
| --- | --- | --- | --- |
| `feat` | A new capability | yes | minor (`0.2.0` → `0.3.0`) |
| `fix` | A bug fix | yes | patch (`0.2.0` → `0.2.1`) |
| `perf` | A measurable speed or memory gain | yes | patch |
| `docs` | Documentation only | no | none |
| `refactor`, `test`, `build`, `ci`, `chore` | Everything that does not change behaviour | no | none |
| `revert` | Reverting an earlier change | yes | patch |

A breaking change adds `!` before the colon (`feat(protocol)!: rename job states`) and explains the
migration in the description. Check a title before you open the pull request:

```sh
task lint:pr-title -- "feat(ui): add the model viewer"
```

The full release process is described in the
[release guide](docs/src/content/docs/contributing/releases.md).

## Working locally

You need Docker with Compose v2 and [Task](https://taskfile.dev/installation/) (named `go-task` on
some Linux distributions). Nothing else is installed on your machine: every tool runs in a container.

```sh
task            # list the tasks
task docs:dev   # documentation site with hot reload
task ci         # everything CI runs
```

## Licence

Glaise3D is released under the [Apache License 2.0](LICENSE). By submitting a contribution you agree
that it is licensed under the same terms (section 5 of the licence).

## Code of conduct

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

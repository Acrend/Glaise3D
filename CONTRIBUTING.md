# Contributing to Glaise3D

Thank you for looking into Glaise3D. The project is at the release-candidate stage: the control
plane, the interface and six model workers exist. The most useful contributions right now are
bug reports from machines other than the reference one (see the
[hardware page](docs/src/content/docs/guide/hardware.md)) and reviews of the
[decision records](docs/src/content/docs/decisions/index.md), of the
[architecture](docs/src/content/docs/architecture/overview.md) and of the
[worker protocol](docs/src/content/docs/architecture/protocol.md).

A French presentation of the project is in [README.fr.md](README.fr.md). Contributions are in
English.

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

| Type | Use it for | Counts as | Next version |
| --- | --- | --- | --- |
| `feat` | A new capability | a change for users | minor (`1.2.0` → `1.3.0`) |
| `fix` | A bug fix | a change for users | patch (`1.2.0` → `1.2.1`) |
| `perf` | A measurable speed or memory gain | a change for users | patch |
| `revert` | Reverting an earlier change | a change for users | patch |
| `docs` | Documentation only | upkeep | none |
| `refactor`, `test`, `build`, `ci`, `chore` | Everything that does not change behaviour | upkeep | none |

The owner of the repository chooses the next version from these titles and cuts a release by
pushing a tag: nobody else creates one.

A breaking change adds `!` before the colon (`feat(protocol)!: rename job states`), which makes the
next version a major one, and explains the migration in the description. Check a title before you
open the pull request:

```sh
task lint:pr-title -- "feat(ui): add the model viewer"
```

The full release process is described in the
[release guide](docs/src/content/docs/contributing/releases.md).

## Working locally

You need Docker with Compose 2.24.4 or newer and [Task](https://taskfile.dev/installation/) (named
`go-task` on some Linux distributions). Nothing else is installed on your machine: every tool runs
in a container.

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

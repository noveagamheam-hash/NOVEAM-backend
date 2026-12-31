# Repository agent instructions

## Permanent Git automation workflow

Apply this workflow to every future coding task unless the user explicitly overrides it. Preserve all other instructions in this file.

1. At task start, inspect `git status --short`, the current branch, upstream tracking, and remote configuration. Preserve unrelated user changes; never stash, discard, stage, or commit them automatically.
2. Run `git fetch origin --prune`. If authentication, network access, or configured permissions are unavailable, stop and request guidance.
3. When the working tree is clean and the current branch has an upstream, run `git pull --ff-only`. Stop on divergence or conflicts; never automatically merge or rebase to resolve them. If no upstream exists, inspect the branch relationship before proceeding.
4. For new development, synchronize local `main` with `origin/main` using fast-forward-only operations, then create a descriptive `feature/<description>` or `fix/<description>` branch from synchronized `main` (use `chore/<description>` for maintenance). If switching or synchronization would affect unrelated changes, stop and request guidance. Never branch from stale main or reuse an unrelated task branch.
5. Implement only the requested changes while preserving unrelated modifications.
6. Run relevant tests, linting, and build checks required by the repository and change, plus `git diff --check`. For documentation-only work, validate the documentation and diff; application tests may be marked not applicable with a reason. Do not claim checks passed unless they ran successfully.
7. Review the complete task diff and proposed staged files for secrets, credentials, `.env` files, private keys, and unintended modifications. Never print secret values. If credentials or suspicious sensitive material are detected, stop and request guidance; do not stage, commit, or push it.
8. If all required checks pass, stage only explicit task-related files or hunks (never indiscriminately `git add .` or `git add -A`). Inspect the staged diff, run `git diff --cached --check`, and automatically commit with a descriptive conventional commit message such as `feat: ...`, `fix: ...`, or `chore: ...`. Do not include unrelated pre-existing staged changes.
9. Automatically push the task branch to `origin`, establishing upstream tracking with `git push --set-upstream origin <branch>` when necessary, subject to configured permissions. Verify the destination is the intended feature, fix, or maintenance branch before pushing.
10. Report the commit hash, branch, checks and their results (including skipped checks and reasons), and push status. Report blockers accurately; never imply an unsuccessful commit or push succeeded.
11. Never automatically push directly to `main`, force push, run `git reset --hard`, delete branches, merge pull requests, or deploy production. Do not bypass hooks, branch protections, security controls, or configured permissions.
12. Stop and request guidance if tests or other required checks fail, credentials are detected, conflicts or divergence occur, or permissions are unavailable. Leave unrelated work intact.

Recommended repository-local Git settings: `pull.ff=only`, `fetch.prune=true`, `push.default=simple`, and `push.autoSetupRemote=true`. These settings supplement this workflow; AGENTS.md instructs coding agents and does not install a background service or Git hook.

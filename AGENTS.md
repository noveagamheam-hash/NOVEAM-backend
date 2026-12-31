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

## NOVEAM and NOVIOKROS Git, GitHub and CI/CD automation (2026-12-31)

Apply this policy to future Codex development tasks for NOVEAM and NOVIOKROS repositories unless the user explicitly overrides it. Preserve all existing project-specific instructions. This updated policy supersedes only conflicting clauses of the older Permanent Git automation workflow: fetch all remotes, reuse the current task branch when appropriate, permit the controlled force-with-lease procedure below, and permit merges/deployments only under the approval conditions below. All other project instructions remain in force.

### Discover and synchronize

- At task start run `git status --short`, inspect staged and unstaged changes, current branch, upstream, and `git remote -v`. Identify the actual repository and GitHub destination; never assume identical remotes, base branches, permissions, or deployments across repositories. Redact credential-bearing URLs.
- Verify `gh auth status` and repository access with `gh repo view <repository> --json nameWithOwner,viewerPermission,defaultBranchRef`. Use Git CLI and GitHub CLI from the shell, including the Visual Studio Community 2026 terminal. If `gh` is not on PATH, use its verified installed path; do not reinstall or alter authentication silently.
- Execute `git fetch --all --prune`. Stop and request guidance on unavailable authentication, network access, or permissions. Do not bypass sandbox permissions or Git ownership checks.
- Detect unmerged paths and divergence against upstream. Run `git pull --ff-only` only with a clean working tree and an existing upstream. Stop on divergence or conflicts; never resolve them by automatic merge, rebase, reset, or stash. With no upstream, inspect remote branch relationships before establishing tracking.
- Preserve unrelated staged, unstaged, and untracked user changes. Never discard, stash, stage, or commit them automatically. If safe synchronization or branch switching would affect them, stop and request guidance.

### Branch and implement

- For new development, fast-forward local `main` from the verified remote's `main` before branching (use the documented repository base when different). Create descriptive `feature/`, `fix/`, `refactor/`, or `hotfix/` branches; `chore/` is suitable for maintenance. Never branch from stale main or do routine development directly on main.
- Reuse an existing branch only when its changes, base, upstream, and open PR belong to the same task. Do not reuse an unrelated branch. Establish tracking on the verified destination when pushing.
- Implement only the requested changes. Inspect repository instructions, toolchain, test commands, CI workflows, branch protections, and deployment triggers before deciding how to validate or publish changes. This initial configuration task changes instruction documents only and must not deploy production.

### Validate and secure

- Run applicable unit and integration tests, lint, type checks, build validation, and regression checks required by the project and change. Run `git diff --check`. Report checks actually run and their results. For documentation-only changes validate the instructions and diff; application tests can be skipped with that explicit reason.
- Review the entire task diff, new files, and proposed staged paths for unintended modifications and exposed credentials. Verify `.gitignore` before staging; ignored files are not automatically safe, and tracked secrets remain tracked. Use an available repository secret scanner plus manual diff review; if no scanner exists, report the manual review's limits without claiming a full audit. Never print secret values.
- Never commit secret-bearing `.env` files, Firebase service-account credentials, LiveKit API secrets or worker tokens, OpenAI API keys, Neon database credentials, Render deployment secrets, Supabase service-role keys, GitHub access tokens, or private certificates/keys. Stop and request guidance if credentials or suspicious sensitive material are detected. Do not silently delete credentials or rewrite history.
- Stop and request guidance if any required validation fails, conflicts/divergence occur, permissions are unavailable, or publishing could trigger production before an approved merge. Do not bypass hooks, required checks, reviews, security controls, or branch protections.

### Commit and push

- After required checks pass, stage only explicit task-related files or hunks, never indiscriminately `git add .` or `git add -A`. Preserve pre-existing staged changes. Review `git diff --cached` and run `git diff --cached --check` before committing.
- Automatically create a descriptive conventional commit (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`, etc.) for validated changes. Do not create empty commits. Report the commit hash.
- Automatically push validated commits to the verified GitHub task branch using `git push --set-upstream <remote> <branch>` when tracking is missing. Never push routine changes directly to main. Confirm the destination and check that existing CI/provider branch triggers will not deploy production from the task branch.
- Verify synchronization after pushing by fetching the destination branch and comparing local HEAD with its remote-tracking ref (ahead/behind must be zero). Report hook, authentication, network, or push failures accurately and stop for guidance.

### Pull requests and approved merges

- PR creation is optional: perform it only when requested or enabled for the task. Use `gh pr list` for the verified repository, head branch and base to find an existing open PR before `gh pr create`; avoid duplicates. Target main unless repository instructions specify another base.
- Include summary, affected components, test results, security checks and their limits, and deployment implications. Use structured arguments or a body file for multiline text. Report the existing or created PR URL.
- Never merge without explicit user approval for the intended PR. Before an approved merge, verify required GitHub status checks, mergeability, branch protection rules, outstanding reviews and unresolved review comments/threads; report conflicts or unresolved issues and stop when requirements are unmet. Approval never overrides protections.

### Production deployment

- Production deployment may proceed only after an explicitly approved merge into main (or the documented production base), using the repository's existing CI/CD and required deployment approvals. Do not directly deploy a feature branch or create a replacement pipeline as part of this policy setup.
- Preserve Hostinger, Render, LiveKit Cloud, Neon, Firebase and all other existing integrations. Inspect provider configuration and CI triggers per repository; do not assume a successful GitHub workflow proves an external provider deployed.
- Observe the existing post-merge deployment; trigger it only through the established approved mechanism when necessary. Verify the relevant commit, deployment status, and available documented health checks. Report unavailable provider access, missing health checks, pending approvals, and deployment failures. Never bypass required deployment approvals or invent health endpoints.

### Controlled history rewrites

- Never use unrestricted `git push --force`. A history rewrite is not routine synchronization: it must be intentional and within the authorized task. Force-with-lease is eligible only on an unprotected, unshared feature task branch with verified exclusive ownership. Never force-push main, production, protected, shared, or unknown-ownership branches.
- Before rewriting, fetch the exact destination ref, record and verify its expected full remote commit and confirm no unexpected remote work. After the intentional rewrite, recheck the live destination against that recorded commit. Push only with an explicit lease: `git push --force-with-lease=refs/heads/<branch>:<expected-oid> <remote> HEAD:refs/heads/<branch>`.
- Stop on unexpected remote changes, rejected leases, or uncertain branch eligibility. Never refresh a lease merely to overwrite someone else's changes. Never automatically hard reset, delete branches, merge without explicit approval, or deploy outside the approved process.

### Final report and tool scope

At the end of every development task report repository name, current branch, pull status, modified files, test results (including skips and reasons), security scan results and limits, commit hash, push/synchronization status, PR URL if applicable, merge approval status, deployment status if applicable, and remaining blockers.

Recommended Git settings are `pull.ff=only`, `fetch.prune=true`, `push.default=simple`, and `push.autoSetupRemote=true`; verify effective settings and repository overrides. These instructions guide Codex CLI across repositories and when launched from Visual Studio Community 2026. AGENTS.md does not install a background service, control manual Visual Studio/Git operations, or itself create/enforce GitHub CI, branch protections or deployment approvals. Preserve existing CI/CD; enforce protections through established repository/provider settings. Global scope is the active CODEX_HOME/AGENTS.md (default ~/.codex/AGENTS.md); a nonempty AGENTS.override.md can supersede it, and repository/nested instructions must be checked for conflicts.

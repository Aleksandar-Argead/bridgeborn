````markdown
---
name: merge
description: "Merge the current change into main on Aleksandar-Argead/bridgeborn. Use only when the user has asked to merge or land that change, including Merge Change or /merge. Do not use for review, preparation, or installing this skill."
type: workflow
lifecycle: active
disable-model-invocation: true
metadata:
  delta-action: land
---

# Merge

Merge the change the user asked to land into `main`. Stop when `main` contains the change. Do not open a pull request.

Invocation is the request. When the user runs `/merge`, chooses Merge Change, or otherwise asks to merge or land the change, start this workflow. Do not ask whether they want to merge, and do not answer `/merge` by saying you are waiting for an explicit merge request. Stop only for a real blocker: unclear scope, secrets, a conflict that cannot be resolved as specified below, or a failed push.

Success is `origin/main` containing the change. If you stop early, say that nothing has merged. If the feature branch was pushed but the merge into `main` failed, say the branch was pushed, nothing has merged into `main`.

## Repository rules

- Remote: `origin` is `git@github.com:Aleksandar-Argead/bridgeborn.git`. Push and fetch with `git` over that SSH remote. Do not change the remote URL, do not switch it to HTTPS, and do not let `gh` push or fork.
- Base branch: `main`.
- History, from the submission checklist in `README.md`: do not squash, rebase, or force-push. Do not amend a commit that has already been pushed. Do not run `git rebase`, `git push --force`, `git push --force-with-lease`, or any squash or rebase merge. A regular merge commit is allowed.
- Decisions, from `.worklog/README.md`: a decision is logged in the same commit that first carries it out, and that commit message ends with a `Decision: DN` trailer. Read `.worklog/README.md` for the next id. Do not invent a decision file. If this change does not add one, do not add a trailer.
- Secrets: do not commit `.env`, `.envrc`, keys, tokens, credentials, or other secrets. Do not print token values.

## Checks

This repository has no test script, no GitHub Actions workflows, and no required status checks or branch rulesets. Do not invent a test, lint, or build command, and do not wait for CI before merging. Absent checks are not a failure and are not a reason to stop.

If `git push` is rejected because `main` is protected, stop and report the rejection. Do not force-push and do not treat that as success.

## Workflow

Run git commands with `GIT_EDITOR=true` so Git cannot open an editor. Pass commit and merge messages on the command line.

1. Inspect the change without rewriting it.

   ```sh
   GIT_EDITOR=true git status --short --branch
   GIT_EDITOR=true git rev-parse --abbrev-ref HEAD
   GIT_EDITOR=true git fetch origin
   GIT_EDITOR=true git rev-parse HEAD origin/main
   GIT_EDITOR=true git log --oneline origin/main..HEAD
   ```
````

If the worktree is clean, `HEAD` contains no commits beyond `origin/main`, and there is nothing uncommitted to publish, stop. Report that there is nothing to merge and that nothing has merged.

2. Keep unrelated work out. Stage only files that belong to the requested change. If you cannot tell whether a dirty path belongs to it, stop and ask. Do not stash, reset, or discard unrelated files.

3. Refuse secrets. Inspect the staged and unstaged diff, including filenames, for `.env`, `.envrc`, keys, tokens, and credentials. If any are part of the change, stop without committing or pushing. Report that nothing has merged.

4. Put the change on a feature branch.

   - If `HEAD` is already a branch other than `main`, stay on it.
   - If `HEAD` is `main`, create a branch at the current commit and switch to it before committing: `GIT_EDITOR=true git switch -c <branch>`. Use a short kebab-case name taken from the change. Do not reset `main`.

5. Commit uncommitted work that belongs to the change. Do not amend.

   ```sh
   GIT_EDITOR=true git add -- <paths>
   GIT_EDITOR=true git commit -m "<imperative subject>" -m "<body>"
   ```

   Match the existing history: an imperative subject, then an optional body. If this commit adds a new `.worklog/DN.md` and is the commit that first carries out that decision, end the message with a trailer line `Decision: DN`, using the id from that file and from `.worklog/README.md`. One trailer line per decision.

6. Bring in `origin/main` with a merge, not a rebase. The new changes win conflicts.

   ```sh
   GIT_EDITOR=true git merge origin/main -X ours --no-edit
   ```

   `-X ours` keeps non-conflicting edits from `main` and takes the feature branch, which holds the new changes, for conflicting hunks. `Already up to date` is fine.

   If Git still reports a conflict (for example a modify/delete, rename, or binary conflict that `-X ours` did not resolve), stop. Do not edit the conflict by guessing, do not abort unless the user asks, and do not push. List the unmerged paths from `git diff --name-only --diff-filter=U` and report that nothing has merged.

7. Push the feature branch. Never force-push.

   ```sh
   GIT_EDITOR=true git push -u origin HEAD
   ```

   If the push is rejected, stop and report the error. Say that nothing has merged. Do not retry with `--force` or `--force-with-lease`.

8. Merge the feature branch into `main` and push.

   ```sh
   GIT_EDITOR=true git switch main
   GIT_EDITOR=true git pull origin main
   GIT_EDITOR=true git merge <branch> --no-edit
   GIT_EDITOR=true git push origin main
   ```

   The merge should be clean because `origin/main` was already merged into the feature branch. If it is not, stop and report the conflict. Do not force-push. Do not squash.

   If the push of `main` is rejected, stop and report the error. Say that nothing has merged into `main`.

9. Confirm the result, then stop.

   ```sh
   GIT_EDITOR=true git fetch origin
   GIT_EDITOR=true git log --oneline origin/main -5
   GIT_EDITOR=true git rev-parse HEAD origin/main
   ```

   Report that the change has been merged into `main` and that `origin/main` is up to date with the feature branch. Do not open a pull request.

```

```

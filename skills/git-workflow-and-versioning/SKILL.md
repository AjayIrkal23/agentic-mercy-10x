---
name: git-workflow-and-versioning
description: "Commits, branches, merge conflicts and pull requests the owner's way. Use when he says commit, push, merge or make a PR, when a merge or rebase has conflicts, or before undoing something in git. A push that deploys: also shipping-and-launch."
---
# Git

He says when to commit and when to push. "Commit" does not include a push, and a push to a branch that deploys is a deploy
(`shipping-and-launch`). An agent commits only when its brief quotes his word for it.

## Commit

- Look at `git status` and the whole diff first. His folder often holds unfinished work from another session: commit only the files of
  this task, by name, not with `git add -A`. Mention what you left out.
- No secrets (`.env*`, keys, tokens, dumps with real data), no build output, no debug lines. The repository's hooks run; do not skip them
  with `--no-verify`.
- One logical change per commit. Follow the repository's own message style; otherwise `type(scope): what it does`, in the imperative, with
  the reason in the body when it is not obvious.
- Close with the attribution lines of the session, once, exactly as given.

## Things that have no way back

`reset --hard`, `checkout -- <file>`, `restore`, `clean -fd`, `stash drop`, `branch -D`, `push --force` can destroy work that exists nowhere
else. Take back your own change with an edit, or ask. A pushed commit is undone with `git revert`. If a force push is really needed,
`--force-with-lease`, on your own branch.

## Merge conflicts

1. See what is going on: `git status`, both sides (`git log --merge -p <file>`), and why each side changed.
2. Keep both intentions. If they exclude each other, take the one that fits the goal of the merge and say what was lost. Do not invent a
   third behaviour.
3. Lockfiles and generated files: take one side and run the generator again.
4. Search for left-over markers, run types and tests, stage only the files you resolved. Finishing the merge is a commit: do it when he
   asked for the merge, otherwise stop there and tell him. No `--abort`.

## Pull request

Use the repository's template (`.github/PULL_REQUEST_TEMPLATE.md`). Otherwise: what changes for the user, why, how it was checked, what is
risky, pictures for anything visible. `gh pr create`, then read the checks with `gh pr checks` until they are done.

Work beside another session belongs in its own worktree; look with `git worktree list` before you make one, and remove it afterwards.

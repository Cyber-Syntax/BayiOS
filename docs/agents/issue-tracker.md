# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body "..."`. Use a heredoc for multi-line bodies.
- **Read an issue**: `gh issue view <number> --json number,title,body,labels,comments`.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'` with appropriate `--label` and `--state` filters.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Close**: post the explanation with `gh issue comment <number> --body "..."`, then `gh issue close <number>`.

## Parent and sub-issue convention

- Every new request starts as a **parent issue** titled `<category>: <module>` — e.g.
  `feat: teklifler`, `bug: teklifler`, `research: teklifler`. The categories are `feat`, `bug`,
  and `research`; add another only when a module genuinely needs a different axis.
- The parent body keeps the whole backlog as a markdown task list (`- [ ]`). Rough, scattered
  notes go there first, verbatim enough to preserve their intent; a parent is a container, not a
  single deliverable.
- A concrete, ready item is promoted to a **sub-issue** under its parent: create the issue, then
  `POST repos/{owner}/{repo}/issues/{parent}/sub_issues` with `{"sub_issue_id": <numeric issue id>}`.
  Do not open standalone issues that repeat a topic already listed under a parent.
- Tick a parent checkbox only when the matching sub-issue is closed.
- Issue titles and bodies are Turkish (the user's working language); repository docs, code, and
  commits stay English. The tracker is Turkish-only: superseded English issues are migrated into the
  Turkish parents and deleted (GraphQL `deleteIssue`), not kept around as history.

Infer the repository from `git remote -v`; `gh` does this automatically when run inside this clone. The configured repository is `Cyber-Syntax/BayiOS`.

## Pull requests as a triage surface

**PRs as a request surface: no.**

When a skill explicitly works with pull requests, use the corresponding `gh pr` commands to read, comment, label, or close them.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Read it with `gh issue view <number> --json number,title,body,labels,comments`.

# Maintainer checklist: first GitHub upload

The source folder is the **only** publication root. The installed helper, profile, board, acceptance project, diagnostics and rollback folders must stay private. The source ZIP is an alternative transport, not a file to track in Git. It does not include `.git` or private test results. Inspect hidden files as well as visible ones.

## Review locally

1. Confirm you have redistribution rights for the original work and that [LICENSE](../LICENSE), [notices](../THIRD_PARTY_NOTICES.md) and the embedded NOTICE remain intact. Review [security](../SECURITY.md) and [verification limits](VERIFICATION.md). Check for unexpected paths, personal data, credentials, hidden files and binaries. Run a trusted secret scanner before making a repository public. A pattern check is not a guarantee.
2. In Git Bash at the source root, inspect `git status --short --branch` and `git remote -v`. If using an extracted ZIP instead of a prepared checkout, initialize with `git init -b main` **only in a new directory outside any existing repository**. Add reviewed paths explicitly:

```bash
git add -- .gitattributes .gitignore .github LICENSE THIRD_PARTY_NOTICES.md README.md CHANGELOG.md SECURITY.md CONTRIBUTING.md acceptance docs flow modes redteam skills tools windows SHA256SUMS.txt
git diff --cached --check
git diff --cached --stat
git diff --cached
git ls-files
```

3. Verify `SHA256SUMS.txt`, run the [tests](TESTING.md) and `python -IB -X utf8 tools/release_check.py`, confirm no runtime artifacts entered the index, and review the workflow's permissions and potential Actions usage. Expected negative fixtures include an inert private-key header, a fake URL and dummy environment variables. They contain no signing material or usable login. Inspect rather than ignoring scanner alerts.
4. For a future change, stage only the reviewed files first. To regenerate the inventory **from tracked/non-ignored files** with LF newlines, run this from the repository root. It replaces only `SHA256SUMS.txt`; review the resulting diff. Preserve pinned file bytes.

```bash
set -e
python -IB -X utf8 tools/release_check.py --write
python -IB -X utf8 tools/release_check.py
git add -- SHA256SUMS.txt
git diff --cached --check
sha256sum -c SHA256SUMS.txt
```

## First commit and private remote

Only the owner should choose a Git identity, destination and visibility. Use a verified or GitHub-provided private email. Set identity locally if needed. Replace placeholders; never paste a token, code or credential into chat or a remote URL.

```bash
git config --local user.name 'YOUR COMMIT NAME'
git config --local user.email 'YOUR VERIFIED OR NOREPLY ADDRESS'
git commit -m 'Package Hermes Augmentor 1.0.0 with Hermes+++, skills, lessons and Agent 1.0.6 baseline'
git status --short --branch
```

**The following commands authenticate and publish.** Only use after approval, with GitHub CLI installed, the intended account selected, no existing `origin` and a new repository name. Check organization policy and permissions for `.github/workflows` first. If a repository already exists, stop and inspect it; never force-push or replace a remote automatically.

```bash
gh auth status
# If needed, authenticate privately with gh auth login --web and check again.
gh repo create OWNER/hermes-augmentor --private --source=. --remote=origin --push
gh repo view OWNER/hermes-augmentor --json url,visibility,defaultBranchRef
git rev-parse HEAD
git ls-remote origin refs/heads/main
gh run list --limit 5
```

Confirm the remote SHA equals local HEAD, visibility is private, the README renders, all CI jobs pass and no secrets were detected. Configure branch protection, review requirements, security reporting and secret scanning where available. A public release requires a separate review and decision.

## Releasing an archive

After approving the exact commit, use `git archive --format=zip --prefix=hermes-augmentor/ --output=../hermes-augmentor-source.zip HEAD` with a **new** output filename. Compute its SHA-256, extract in a fresh folder, verify the inventory and rerun the portable tests. Publish the ZIP digest separately via a trusted channel. Archive bytes can differ with timestamps and commit metadata even when the file inventory matches. Never use the source ZIP as input to the launcher's component updater. State host requirements, observed tests, external dependencies and untested acceptance lanes in release notes.

# Contributing

1. Use a branch in a trusted checkout. Keep changes small and include a reproducer that fails before the fix. Use only synthetic projects, temporary directories and dummy values in tests. Never mutate an existing profile, working directory or user-owned fixture from a test.
2. Run the [portable suite](docs/TESTING.md) and the applicable isolated integration checks. Keep all four plugins standard-library only. Preserve separation between model drafts, human commands, native board state, workspace review and authorized security scope. Test denials as well as success.
3. The four plugin directories are **pinned payloads**. Do not silently rehash local edits. For a new release, review the content, update versions and hashes together, regenerate the release pins from trusted distributions and retest. Preserve line endings and [notices](THIRD_PARTY_NOTICES.md). A launcher host change separately requires rehearsal and explicit owner approval.
4. Update the relevant guide and [changelog](CHANGELOG.md). Record durable, generalizable lessons in [docs/LESSONS-LEARNED.md](docs/LESSONS-LEARNED.md) and update `skills/` when a rule/tool changes.
5. Run `python -IB -X utf8 tools/release_check.py --write` (regenerates the LF [source inventory](docs/PUBLISHING.md) from tracked files), stage reviewed changes and inspect `git diff --cached --check` and the full patch. Never add a real config, archive, private log, database or customer example.
6. In the pull request describe risk, test environment, results, what remains untested, data migrations and rollback. Do not claim a live trial based on CI. For private reports use [Security](SECURITY.md).

Contributions must be yours to license under the [MIT license](LICENSE), with appropriate attribution for third-party material.

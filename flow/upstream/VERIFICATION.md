# Testing Project Context

From `flow/upstream/` with a writable temporary directory:

```sh
python -B -W error -m unittest discover -s tests -v
python -B demo.py
```

The tests exercise the owner API against SQLite and the native handlers with controlled host bindings. `tests/test_examples.py` executes the JSONL walkthrough in [API.md](API.md) using temporary files, not an installed profile. The demo indexes harmless sample files, skips a credential-like fixture, resolves a search hit, recovers a review checkpoint in another process, deletes a decision and verifies cleanup. The JSON should contain `"cleaned": true`.

Use `bash check-host.sh` only on trusted code with a matching Hermes CLI. It checks a disposable profile, not a live Desktop session. The fixture does not grant write access to actual workers. See [test layers](../../docs/TESTING.md) and [reported results](../../docs/VERIFICATION.md).

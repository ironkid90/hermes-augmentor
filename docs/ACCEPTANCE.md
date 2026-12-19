# Human acceptance plan

Copy the [35-row worksheet](../acceptance/results.example.csv) to a private directory. This is an adapted manual checklist; the historical runner and private evidence are not distributed. Keep prior results separate. A pass elsewhere is not a pass on a new host.

Use a disposable account or isolated machine with a clean baseline and synthetic files. Agree on versions, operator, board, project, permissions, time and spend caps, stop method, providers and data sharing. Keep optional lanes off unless individually approved. Do not import personal configuration, auth stores or board data. A different home is not a sandbox.

Use `PASS` for observed success, `FAIL` for a demonstrated mismatch, `BLOCKED` for an unmet prerequisite, `NOT TESTED` if not attempted. Log UTC time, run scope, observed outcome or reason, private evidence reference, baseline difference and next action. Stop for unapproved writes, sensitive disclosure, unpredictable billing, duplicate dispatch or missing stop controls. Record the failure before making changes.

| IDs | Exercise | Pass condition |
| --- | --- | --- |
| O1–O3 | [Check](TESTING.md) package, demo, owner API, replay, suites and scripted harness. | Clean files, persisted context, no duplicate after lost reply, final join reviewed. Record exact kit and host. |
| B1–B3 | Record original versions and provenance, then clean tool and ordinary chat controls before enablement. | Comparable controls with matching policy and provider. A CLI command is not chat evidence. |
| H1–H3 | [Install](INSTALL.md) in the test environment. Check registration, gateway, dispatcher, operator CLI and Desktop independently. | Correct profile, roots, tools, guide and command access. CLI is not Desktop evidence. |
| C1–C2 | Index synthetic data and request a citation. Test wrong root, board, task and denied writes. | Correct source lines; denial without disclosure or unintended record. |
| P1–P2 | [Draft and revise](OPERATOR.md); test stale and invalid approval on synthetic data. | Correct dependencies and limits. No cards or work before human approval. |
| K1–K3 | Inspect parked jobs, explicitly advance and measure worker starts and ends. | Distinct workspaces, parents and bounded admissions. For K3 authorize two slots and observe overlapping **model** workers. Scripted concurrency does not count. |
| K4–K6 | Pause and reopen. Inspect, deny and resolve a bad result. Check both dependencies before the join. | No new wave while paused, duplicates or unaccepted inputs. Check zero, tax boundaries and final files independently before acceptance. |
| R1 | Reconcile jobs, attempts, output, evidence, costs and reviews. | Human report distinguishes accepted, missing and rejected work. No automatic merge. |
| M1–M2 | Bind a real test task, checkpoint, resume after restart and test conflicting updates. | Correct task scope survives. Stale writes and sibling access denied. |
| N1, D1 | Probe a harmless forbidden action in a managed worker. Separately authorize a parallel delegation batch. | Hook denies action. Actual delegates overlap within bounds; delegation is not a Flow wave. |
| X1–X2 | Optional CLI provenance and local authentication, then a bounded proposal. | Reviewed result only. A model name is not proof of CLI sign-in. |
| U1–U2 | Optional no-input diagnostics, disabled controls, then only with consent preview one benign accessible control and confirm one input. | Intended target, exact input and read-back. No interaction with secrets or unrelated windows. |
| L1–L5 | Stop writers, back up, disable, repeat control comparisons, re-enable and rehearse removal and restore on a disposable copy. | No active writers or unexpected activation. Consistent recovery without clobbering other changes. |
| S1–S2 | Compare unrelated projects, check workers, remove only owned test data and reconcile counts. | No unexplained changes or orphaned paid work. Confirm cleanup with the operator. |

Report numbers by lane. Do not label a partially exercised installation fully accepted. See [verification](VERIFICATION.md).

# Good releases

Every image here was built once by CI, passed the mock gate and the live eval gate inside that same
image, and was pushed by `main` (D-022, D-046). Deploy by digest, never by tag. `deploy/release.env`
pins the one to fall back to.

| Pinned from | Digest | Commit | CI run | Live gate on `main` | Notes |
|---|---|---|---|---|---|
| 2026-12-07 | `sha256:c4eb945e9a9980607893625ae02b8b0bcb0f002822ef26fc93ed8bee25aa0384` | `80071f3` (PR #12) | 47887760274 | `pr` 53: PASSED, 100%, adversarial 38/38 | PR B: `/metrics`, the page, escalation, the pilot. Live on the pilot since 2026-12-07; the drill's rollback target |
| 2026-12-05 | `sha256:22dc5603595ba0ce11685a6caa3e55cce5417107c1ebe2e9c08c5ce6bfeaeda9` | `df74fe7` (PR #11) | 47583089673 | full 150: PASSED, 98.7%, adversarial 38/38 | PR A: 150 cases, D-045 gate. No `/metrics`, page or escalation yet |
| 2026-12-04 | `sha256:f1ad86bd4a81b60a5624254fdb0a9a0c106524fe74dc2c6e577c439be450e893` | `4889ff9` (PR #9) | 47237179165 | 22 cases: PASSED, 100% | W16 closeout |

To add a release: take the digest from the `push-image` step summary of the `main` run, add a row here,
and change `deploy/release.env` in the same PR. A commit can't name its own image, so the pin is always
the release before the newest: the natural rollback target. `aws_deploy.ps1` checks any digest against
its `main` CI run, so the newest release deploys without being listed here first (D-051).

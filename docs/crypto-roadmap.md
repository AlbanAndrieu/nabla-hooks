# CRYPTO-01 / H13

- Optional pre-commit hook `crypto-tls-verify`: flags explicit Python TLS
  bypasses for review. The hook does not perform data-flow analysis or inspect
  runtime traffic. Use a reviewed, narrow exclusion for test fixtures.
- [Central policy](https://github.com/AlbanAndrieu/nabla-compose/pull/542).
- [Consolidated reports](https://github.com/AlbanAndrieu/nabla-compose/pull/544).
- [SSH inventory](https://github.com/AlbanAndrieu/ansible-workstation/pull/57).
- Next: pin the reviewed hook revision in each consumer, then compare actual
  runtime evidence separately. No automatic global rollout.

## CI acceptance

- Python package passed. The shared lint workflow uses Biome 2.3.10, while
  the base configuration requires 2.6.4. Align the pinned tool and schema
  before acceptance; do not switch off the lint checks.

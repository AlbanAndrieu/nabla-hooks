# CRYPTO-01 / H13
- Optional pre-commit hook `crypto-tls-verify`: flags explicit Python TLS bypasses for review. Not a complete data-flow or cryptographic audit; use precise file exclusion only after review for diagnostic/test fixtures. No automatic global rollout.
- [Central policy](https://github.com/AlbanAndrieu/nabla-compose/pull/542), [SSH inventory](https://github.com/AlbanAndrieu/ansible-workstation/pull/57): gate source changes and compare actual runtime evidence separately.
- Next: fixtures, extend coverage via reviewed Semgrep/Sonar rules; pin hook revision in each consumer after acceptance; no secrets or raw key data.

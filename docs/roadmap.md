# Roadmap nabla-hooks

Table canonique lue par `scripts/agent-pass-triage.py` : une ligne non
`ACCEPTED` est une tâche ouverte, traitée par ordre de priorité.

| ID  | Priorité | Statut  | Sujet                                                                              | Preuve attendue                                                  |
| --- | -------- | ------- | ---------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| H01 | P0       | TESTED  | Migration uv + intégration Jira (token, keyring, hook non bloquant)                | PR Draft depuis `feat/linear-issues-20261101`, CI verte          |
| H02 | P0       | NOT_RUN | Alertes Dependabot de `master` (7 hautes, 3 modérées)                              | PR Renovate/Dependabot de sécurité fusionnées, alertes fermées   |
| H03 | P1       | NOT_RUN | Recette `issue-prefix` contre un vrai serveur Jira (Cloud ou Data Center)          | Commit préfixé sur la Workstation, ticket ouvert et ticket fermé |
| H04 | P2       | NOT_RUN | Nettoyage des fichiers hérités (Jenkinsfile, `pipenv.log`, `pip.conf`, `make.bat`) | Diff de suppression revu, CI verte                               |

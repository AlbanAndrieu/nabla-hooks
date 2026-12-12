# AGENTS.md — nabla-hooks

Source d'autorité pour tout agent (Claude, Codex, OpenCode). `CLAUDE.md` et
`agent.md` ne font qu'adapter l'environnement.

## Passe roadmap

Le choix de la tâche, la porte de qualité et le rapport sont calculés par
`scripts/agent-pass-triage.py`, pas par le modèle :

```bash
python3 scripts/agent-pass-triage.py start  --repo-root "$PWD" --run-id "$PASS_RUN_ID"
python3 scripts/agent-pass-triage.py check  --repo-root "$PWD" --run-id "$PASS_RUN_ID"
python3 scripts/agent-pass-triage.py report --repo-root "$PWD" --run-id "$PASS_RUN_ID"
```

- Porte hors ligne : `uv sync --frozen` puis `uv run --frozen pytest -q tests`,
  sur un HEAD commité et propre.
- Roadmap canonique : [docs/roadmap.md](docs/roadmap.md) ; une ligne
  `| Hxx |` non `ACCEPTED` est une tâche ouverte, traitée dans l'ordre H01 → H04.

## Règles

- Jamais de commit sur `master` ; branche `<type>/<sujet>-<AAAAMMJJ>`, PR en Draft.
- Pas de merge par l'agent, pas de contournement de hook (`--no-verify`, `SKIP`).
- Aucun secret JIRA/Linear/GitHub dans le dépôt, les tests ou les logs.
- Statuts : `CODED`, `TESTED`, `DEPLOYED`, `ACCEPTED`, `NOT_RUN`, avec le SHA visé.

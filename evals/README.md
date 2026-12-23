# Measurements without a model

These scripts run small real Python functions with planted bugs to measure Council's checks. They download nothing and use no model. They execute the sample code directly on your computer, not in Docker.

Run them from the project folder with its Python environment, for example:

```bash
python evals/eval_suggest.py tune
```

| Script | Question | Arguments |
|---|---|---|
| eval_witness.py | Does asking which result is right pick the right edit? | tune, held |
| eval_crashes.py | How often does the new-crash check fire on right and wrong edits? | none |
| eval_effects.py | Does the list of results to check reveal wrong edits? | tune, held |
| eval_gate.py | Do planted bugs predict which edits need a second opinion? | tune, held |
| eval_suggest.py | Do suggested tests catch later bugs? | tune, held |
| eval_checks.py | How many sandbox runs does one task need? | none |

Settings were chosen on `tune`. Planted bugs are simpler than real model mistakes, so expect weaker results in real use.

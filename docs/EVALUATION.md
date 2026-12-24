# Triage Evaluation

`app/triage.py` includes `EVALUATION_DATASET` (8 curated scenarios covering security, compliance, technical, billing, account, and ambiguous tickets) and `evaluate_triage_dataset()`.

Run evaluation via `GET /analytics` (returned under `evaluation`) or in Python:
```python
from app.triage import evaluate_triage_dataset
print(evaluate_triage_dataset())
```

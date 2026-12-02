# Batch Landmarks

Relay workflow that chains [`landmark-modeling`](../../skills/landmark-modeling/SKILL.md) and [`street-level-lookdev`](../../skills/street-level-lookdev/SKILL.md) across a building queue.

## How it runs

1. **Offline modeling (parallel)** — Builds each building's Blender script and FBX in an isolated context without opening Unreal.
2. **Blockout sync & clearance (serial)** — Registers new placements, updates the district blockout if needed, and checks triangle budgets and footprint clearance.
3. **Engine lookdev (serial)** — Runs one building at a time in a fresh Unreal Engine 5.9 context, verifying import hashes, collision, walk-surface probes, and paired day/night captures before marking the row ready for review.

## Files

- `batch_landmarks.py` — Queue runner and agent relay orchestration.
- `landmark_evidence.py` — Receipt validation, file locking, and atomic queue updates.
- `test_landmark_review.py` — Offline unit tests.

## Tests

```bash
python -m unittest discover -s workflows/batch-landmarks -p "test_*.py" -v
```

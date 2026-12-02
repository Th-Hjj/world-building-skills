# Batch Landmarks Workflow

Relay orchestrator that runs `landmark-modeling` and `street-level-lookdev` across a markdown building queue with deterministic verification gates.

## Pipeline

1. **Select Landmarks** — Reads the next `todo` (or resumed `in_progress`) rows from a markdown queue, resolves each asset's `P0` / `P1` / `P2` fidelity tier, and refuses to modify `done` entries.
2. **Relay 1 (`landmark-modeling`, offline / parallel)** — Each asset runs in an isolated context with no engine editor access, authoring `<slug>_facade.py`, rebuilding `.blend`, and exporting `.fbx`.
3. **Phase 1.5 (serial coordinator)** — Atomically registers new placements into `Data/City/normalized/<district>/landmarks.json`, rebuilds the district blockout if changed, and deterministically verifies triangle budget, FBX output, and 2D ground-slice clearance.
4. **Relay 2 (`street-level-lookdev`, serial / single engine writer)** — Runs one asset at a time against the live UE 5.9 editor. Before advancing the queue row to `needs_review`, `landmark_evidence.validate()` checks:
   - `import.json` and `review.json` match `asset_id`, `run_id`, and live FBX SHA-256
   - Replay lookdev script compiles and matches the digest recorded at capture time
   - Offline clearance, asset collision, circulation surface sweep (`walk_surface` or `ride`), and Nanite translucency split all pass
   - Paired multi-weather contact sheets use identical camera poses, distinct rendered frames, and matching SHA-256 digests
   - Editor closeout restored the daylight preset, exited PIE, and saved all dirty packages (`0` dirty)
5. **Relay 3 (`critic`, optional)** — Evaluates rendered contact sheets in a fresh context against the asset's `identity_brief` and the six LookDev red lines.

## Files

- `batch_landmarks.py` — Antigravity `run_workflow` script (configurable via `args`: `district`, `queue_path`, `count`, `asset_ids`, `presets`, `content_root`, `mcp_port`, `parallel_offline`, `enable_critic`, `max_rework`).
- `landmark_evidence.py` — Fail-closed receipt validator, atomic queue/landmark writers, and cross-platform OS file lock (`batch_lock`).
- `test_landmark_review.py` — Offline regression suite covering valid receipts, fault-injection rejections, tier defaults, and queue state transitions.

## Running Tests

```bash
python -m unittest discover -s workflows/batch-landmarks -p "test_*.py" -v
```

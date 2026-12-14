# Odia-English Fusion Calibration Results

Evaluated `odia_mix.mixed_words()` on 30 TTS code-mixed Odia-English clips (`data/codemix_out/sent_01..30`) split 20 tune / 10 held-out (every 3rd clip held out: `sent_03, 06, ..., 30`), plus 2 real Odia podcast clips (`odia_clip_1.wav`, `odia_clip_2.wav`) for false-swap inspection.

## Constants

| Setting | `MIN_SOUND` | `MIN_PROB` | `MIN_DUR` | `SLACK` |
|---|---:|---:|---:|---:|
| **Baseline (current)** | 0.7 | 0.05 | 0.15 | 0.15 |
| **Best on tune** | 0.65 | 0.05 | 0.25 | 0.15 |

## Tune & Held-Out Scores (English Word Precision / Recall / F1 & False Swaps)

| Split | Config | TP / Gold | False Swaps | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|
| Tune (20 clips) | Baseline (0.7, 0.05, 0.15, 0.15) | 31 / 41 | 6 | 83.8% | 75.6% | 79.5% |
| Tune (20 clips) | Best (0.65, 0.05, 0.25, 0.15) | 32 / 41 | 6 | 84.2% | 78.0% | 81.0% |
| Held-out (10 clips) | Baseline (0.7, 0.05, 0.15, 0.15) | 11 / 19 | 2 | 84.6% | 57.9% | 68.8% |
| Held-out (10 clips) | Best (0.65, 0.05, 0.25, 0.15) | 10 / 19 | 2 | 83.3% | 52.6% | 64.5% |

Held-out F1 delta: **-4.23 pts** (go threshold: >= +3.00 pts with held-out false swaps <= 2).

## Top Tune Grid Points

| Rank | `(MIN_SOUND, MIN_PROB, MIN_DUR, SLACK)` | Tune F1 | Tune FP |
|---:|---|---:|---:|
| 1 | `(0.65, 0.05, 0.25, 0.15)` | 81.0% | 6 |
| 2 | `(0.65, 0.02, 0.25, 0.15)` | 81.0% | 6 |
| 3 | `(0.65, 0.05, 0.25, 0.1)` | 81.0% | 6 |
| 4 | `(0.65, 0.0, 0.25, 0.15)` | 81.0% | 6 |
| 5 | `(0.65, 0.05, 0.25, 0.2)` | 81.0% | 6 |
| 6 | `(0.65, 0.1, 0.25, 0.15)` | 81.0% | 6 |
| 7 | `(0.6, 0.05, 0.25, 0.15)` | 81.0% | 6 |
| 8 | `(0.65, 0.02, 0.25, 0.1)` | 81.0% | 6 |
| 9 | `(0.65, 0.02, 0.25, 0.2)` | 81.0% | 6 |
| 10 | `(0.6, 0.02, 0.25, 0.15)` | 81.0% | 6 |

## Held-Out Per-Clip Breakdown

| Clip | Gold EN | Baseline Out (False Swaps) | Best Out (False Swaps) |
|---|---|---|---|
| `sent_03` | problem | problem (0) | problem (0) |
| `sent_06` | train, ticket | ticket, book (book) | book (book) |
| `sent_09` | bank, account | (none) (0) | (none) (0) |
| `sent_12` | project, report | project, report (0) | project, report (0) |
| `sent_15` | manager, plan | manager, plan (0) | manager, plan (0) |
| `sent_18` | camera, video | camera (0) | camera (0) |
| `sent_21` | bill | (none) (0) | (none) (0) |
| `sent_24` | flight, airport | flight, airport (0) | flight, airport (0) |
| `sent_27` | kitchen, fridge, microwave | microwave (0) | microwave (0) |
| `sent_30` | weather, report | whether, report (whether) | whether, report (whether) |

## Real Odia Podcast False-Swap Check (`odia_clip_1`, `odia_clip_2`)

| Clip | Config | Total EN Swaps | Table-Only Swaps | Swap List (in output order) |
|---|---|---:|---:|---|
| `odia_clip_1` | Baseline (0.7, 0.05, 0.15, 0.15) | 0 | 0 | (none) |
| `odia_clip_1` | Best (0.65, 0.05, 0.25, 0.15) | 0 | 0 | (none) |
| `odia_clip_2` | Baseline (0.7, 0.05, 0.15, 0.15) | 6 | 4 | second, am, be, charm, granted, because |
| `odia_clip_2` | Best (0.65, 0.05, 0.25, 0.15) | 7 | 4 | within, second, am, be, charm, granted, because |

## Recommendation

keep current constants `(0.7, 0.05, 0.15, 0.15)`.
Best tune candidate `(0.65, 0.05, 0.25, 0.15)` changed held-out F1 by -4.23 percentage points (68.8% -> 64.5%) with false swaps 2 -> 2, failing the >= +3.0 pt & no-extra-FP gate.
Keep the existing thresholds in `vaani/engine/odia_mix.py` and focus future gains on CTC/lookup coverage for missed English words.

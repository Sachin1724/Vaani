# Single-Utterance Subtitle Sync Results

## Summary (N = 30 per set, language = `or-hi-en`, Silero VAD merged < 400 ms)

| Set | Method | N | \|Start\| <= 150 ms | \|End\| <= 250 ms | Med Start (ms) | Start IQR (ms) | Med End (ms) | End IQR (ms) | Overlaps | Outside > 300 ms (clips) |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- | ---: | ---: |
| codemix | new (`standard`) | 30 | 86.7% | 93.3% | -17.5 | -56.5 to +8.0 | +80.7 | +41.9 to +120.7 | 0 | 2 |
| codemix | old (`profile=None`) | 30 | 86.7% | 86.7% | -17.5 | -56.5 to +8.0 | -159.3 | -198.1 to -119.3 | 0 | 2 |
| svarah | new (`standard`) | 30 | 66.7% | 83.3% | -112.0 | -168.0 to -64.0 | -27.9 | -105.3 to +87.1 | 0 | 5 |
| svarah | old (`profile=None`) | 30 | 66.7% | 43.3% | -112.0 | -168.0 to -64.0 | -270.2 | -345.3 to -173.9 | 0 | 4 |

## 5 Worst Clips — `codemix` (ranked by `new` max boundary error)

| Clip | Dur (s) | VAD Speech (s) | New Start Err (ms) | New End Err (ms) | Old Start Err (ms) | Old End Err (ms) | Cues |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sent_27.wav` | 3.89 | 0.128 – 3.890 | +1172.0 | +80.1 | +1172.0 | -159.9 | 1 |
| `sent_20.wav` | 3.85 | 0.704 – 3.845 | -704.0 | -225.1 | -704.0 | -465.1 | 1 |
| `sent_29.wav` | 4.20 | 1.216 – 4.197 | -316.0 | -537.4 | -316.0 | -777.4 | 1 |
| `sent_22.wav` | 3.31 | 0.064 – 3.309 | -64.0 | -448.9 | -64.0 | -688.9 | 1 |
| `sent_24.wav` | 2.64 | 0.288 – 2.638 | -288.0 | +201.7 | -288.0 | -38.3 | 1 |

## 5 Worst Clips — `svarah` (ranked by `new` max boundary error)

| Clip | Dur (s) | VAD Speech (s) | New Start Err (ms) | New End Err (ms) | Old Start Err (ms) | Old End Err (ms) | Cues |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `281474976883785_f1225_chunk_0.wav` | 5.61 | 0.128 – 5.612 | -128.0 | +507.8 | -128.0 | -292.2 | 2 |
| `281474976879629_f1172_chunk_0.wav` | 10.16 | 0.416 – 9.920 | -416.0 | +20.0 | -416.0 | -220.0 | 2 |
| `281474976883805_f3103_chunk_0.wav` | 5.56 | 0.896 – 5.560 | -396.0 | -40.0 | -396.0 | -280.0 | 1 |
| `281474976883809_f3104_chunk_0.wav` | 5.56 | 0.992 – 5.556 | -392.0 | -315.7 | -392.0 | -555.7 | 1 |
| `281474976879627_f1171_chunk_0.wav` | 4.52 | 0.384 – 4.516 | -384.0 | -376.4 | -384.0 | -616.4 | 1 |

## Interpretation

There is no single constant offset across datasets: start error is centered near `-17.5 ms` on clean TTS (`codemix`, IQR `-56.5..+8.0 ms`) versus `-112.0 ms` on real speech (`svarah`, IQR `-168.0..-64.0 ms`), with outliers spanning `-704 ms` to `+1172 ms`.
On `svarah`, the ~`-112 ms` negative bias matches the `pos[0] += 0.1` step order in `vaani/engine/meeting.py:445` (clock read before advancing) combined with `_Segmenter` lead/RMS onset triggering earlier than Silero VAD, whereas `codemix` clips start near `0 s` so they cannot go negative beyond `-onset`.
On cue endings, `PROFILES['standard']` (`new`) cuts end error sharply over `profile=None` (`old`) — raising `|End| <= 250 ms` from `43.3%` to `83.3%` on `svarah` (`MedEnd -270.2 ms` to `-27.9 ms`) and `86.7%` to `93.3%` on `codemix` — with `0` overlaps and `0` non-monotone cues in all cases.

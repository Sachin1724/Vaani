# Subtitle Sync Gate Results (`or-hi-en`, `profile=standard` vs `profile=None`)

Evaluated with `vaani/sync_gate.py` against Silero VAD (`faster_whisper.vad.get_speech_timestamps`, `threshold=0.45`, `min_speech_duration_ms=100`, `min_silence_duration_ms=200`, `speech_pad_ms=0`).

## Old (`profile=None`) vs New (`profile=standard`) per Clip

| Clip | VAD Regions | Mode | Cues | Starts <= 150 ms | Median Abs Start Err | Median Signed Start Offset | Median End Err | Overlaps | `validate()` Issues |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `hi_clip_1.wav` | 7 | old (`None`) | 9 | 22.2% | 1216.0 ms | -282.0 ms | 373.0 ms | 0 | 8 |
| `hi_clip_1.wav` | 7 | new (`standard`) | 7 | 14.3% | 1384.0 ms | -816.0 ms | 643.0 ms | 0 | 3 |
| `hi_clip_2.wav` | 7 | old (`None`) | 9 | 22.2% | 384.0 ms | -48.0 ms | 150.0 ms | 0 | 7 |
| `hi_clip_2.wav` | 7 | new (`standard`) | 8 | 37.5% | 272.0 ms | -24.0 ms | 242.5 ms | 0 | 3 |
| `en_clip_1.wav` | 2 | old (`None`) | 8 | 12.5% | 5733.0 ms | +5733.0 ms | 4101.0 ms | 0 | 9 |
| `en_clip_1.wav` | 2 | new (`standard`) | 9 | 11.1% | 5832.0 ms | +5832.0 ms | 5547.0 ms | 0 | 5 |
| `odia_clip_1.wav` | 5 | old (`None`) | 7 | 14.3% | 1407.0 ms | +1368.0 ms | 2074.0 ms | 0 | 5 |
| `odia_clip_1.wav` | 5 | new (`standard`) | 9 | 33.3% | 1368.0 ms | -122.0 ms | 2199.0 ms | 0 | 0 |
| `odia_clip_2.wav` | 3 | old (`None`) | 6 | 16.7% | 3942.0 ms | +3869.0 ms | 3180.0 ms | 0 | 4 |
| `odia_clip_2.wav` | 3 | new (`standard`) | 9 | 33.3% | 3198.0 ms | +120.0 ms | 2440.0 ms | 0 | 1 |

## Observed Totals & Median Signed Start Offset

- **Old (`profile=None`):** 39 total cues, 7/39 (17.9%) within 150 ms of a VAD onset, 0 overlaps, 33 `validate()` issues.
- **New (`profile=standard`):** 42 total cues, 11/42 (26.2%) within 150 ms of a VAD onset, 0 overlaps, 12 `validate()` issues (-63.6% fewer readability/timing issues).
- **Exit code:** `1` on all 5 clips (`starts<=150ms < 90%`).
- **Observed median signed start offsets (`cue.start - nearest_vad_onset`):**
  - Per clip (new): `-816.0 ms` (`hi_clip_1`), `-24.0 ms` (`hi_clip_2`), `+5832.0 ms` (`en_clip_1`), `-122.0 ms` (`odia_clip_1`), `+120.0 ms` (`odia_clip_2`).
  - Note: No constant +100 ms clock shift is observed across the clips (`hi_clip_2` is `-24.0 ms`, `odia_clip_1` is `-122.0 ms`, `odia_clip_2` is `+120.0 ms`); the large offsets (e.g. `en_clip_1` `+5832.0 ms`) occur because continuous 10–17 s podcast runs with only 2 VAD regions are split mid-speech into 7–9 readable 2-line cues (`max_line=42`, `max_dur=7.0 s`), so interior cue starts align with clause/line breaks rather than VAD silence-to-speech onsets.

# 3-Way Language ID Calibration Results (`or` / `hi` / `en`)

Evaluated on **205** windows (3-6 s) using leave-one-source-out (LOSO) cross-validation.

> **Important sample-size caveat:** Hindi (`hi`) has only **20 windows** from **2 podcast clips** (`hi_clip_1.wav` and `hi_clip_2.wav`), compared to 105 Odia windows and 80 English windows. Hindi recall and LogisticRegression weights for Hindi are therefore based on a small, 2-clip sample.

## Dataset Windows by Source

| Source | True Lang | Windows |
|---|---|---:|
| `odiatts` | `or` | 60 |
| `odia_clip_1` | `or` | 10 |
| `odia_clip_2` | `or` | 10 |
| `codemix` | `or` | 25 |
| `en_clip_1` | `en` | 10 |
| `en_clip_2` | `en` | 10 |
| `svarah` | `en` | 60 |
| `hi_clip_1` | `hi` | 10 |
| `hi_clip_2` | `hi` | 10 |

## Leave-One-Source-Out Summary

| Classifier | Macro-F1 | Accuracy | Recall (`or`) | Recall (`hi`) | Recall (`en`) |
|---|---:|---:|---:|---:|---:|
| `lid3.pick` (rule) | 0.8873 | 0.8878 | 0.9238 | 0.8500 | 0.8500 |
| `LogisticRegression` (LOSO) | 0.9752 | 0.9756 | 0.9714 | 0.9500 | 0.9875 |

## Per-Source Held-Out Accuracy

| Source | True Lang | N | `lid3.pick` Acc | `LogisticRegression` Acc |
|---|---|---:|---:|---:|
| `odiatts` | `or` | 60 | 0.9333 | 0.9500 |
| `odia_clip_1` | `or` | 10 | 0.9000 | 1.0000 |
| `odia_clip_2` | `or` | 10 | 1.0000 | 1.0000 |
| `codemix` | `or` | 25 | 0.8800 | 1.0000 |
| `en_clip_1` | `en` | 10 | 0.2000 | 1.0000 |
| `en_clip_2` | `en` | 10 | 0.9000 | 1.0000 |
| `svarah` | `en` | 60 | 0.9500 | 0.9833 |
| `hi_clip_1` | `hi` | 10 | 0.9000 | 0.9000 |
| `hi_clip_2` | `hi` | 10 | 0.8000 | 1.0000 |

## Detailed Classification Reports (LOSO Pooled)

### `lid3.pick`
```
precision    recall  f1-score   support

          or     0.8899    0.9238    0.9065       105
          hi     0.9444    0.8500    0.8947        20
          en     0.8718    0.8500    0.8608        80

    accuracy                         0.8878       205
   macro avg     0.9020    0.8746    0.8873       205
weighted avg     0.8882    0.8878    0.8875       205
```

### `LogisticRegression`
```
precision    recall  f1-score   support

          or     0.9808    0.9714    0.9761       105
          hi     1.0000    0.9500    0.9744        20
          en     0.9634    0.9875    0.9753        80

    accuracy                         0.9756       205
   macro avg     0.9814    0.9696    0.9752       205
weighted avg     0.9759    0.9756    0.9756       205
```

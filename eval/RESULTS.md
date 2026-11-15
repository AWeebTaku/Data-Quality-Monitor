# Detection quality

200 seeds per cell. Clean batches have random size (1.5k-2.5k rows) and a 3% baseline null rate in `note`.

## Detection rate by anomaly and severity (history = 12 runs)

| anomaly | severity | adaptive | fixed thresholds |
|---|---|---|---|
| missing | 0.01 | 2% | 3% |
| missing | 0.02 | 44% | 44% |
| missing | 0.05 | 100% | 100% |
| missing | 0.1 | 100% | 100% |
| missing | 0.25 | 100% | 100% |
| duplicates | 0.005 | 0% | 0% |
| duplicates | 0.01 | 100% | 100% |
| duplicates | 0.02 | 100% | 100% |
| duplicates | 0.05 | 100% | 100% |
| duplicates | 0.15 | 100% | 100% |
| mean shift | 0.1 | 0% | 0% |
| mean shift | 0.25 | 100% | 100% |
| mean shift | 0.5 | 100% | 100% |
| mean shift | 1 | 100% | 100% |
| mean shift | 2 | 100% | 100% |
| variance | 1.2 | 86% | 86% |
| variance | 1.5 | 100% | 100% |
| variance | 2 | 100% | 100% |
| volume | 0.1 | 2% | 0% |
| volume | 0.2 | 8% | 0% |
| volume | 0.3 | 28% | 6% |
| volume | 0.4 | 64% | 22% |
| volume | 0.6 | 100% | 92% |
| volume up | 0.2 | 2% | 8% |
| volume up | 0.3 | 10% | 18% |
| volume up | 0.6 | 53% | 59% |
| type change |  | 100% | 100% |
| column dropped |  | 100% | 100% |

## False-positive rate on clean batches (95% Wilson CI)

| history length | adaptive | fixed thresholds |
|---|---|---|
| 3 | 2% (0.8%-5.0%) | 2% (0.8%-5.0%) |
| 5 | 4% (2.4%-8.3%) | 2% (0.5%-4.3%) |
| 12 | 0% (0.1%-2.8%) | 0% (0.1%-2.8%) |
| 30 | 0% (0.0%-1.9%) | 2% (0.8%-5.0%) |

## False-positive rate when the baseline null rate is volatile (1-9% per batch)

| history length | adaptive | fixed thresholds |
|---|---|---|
| 5 | 4% (2.4%-8.3%) | 30% (24.5%-37.2%) |
| 12 | 2% (0.5%-4.3%) | 22% (17.3%-28.8%) |
| 30 | 0% (0.1%-2.8%) | 29% (23.2%-35.6%) |

Overall (adaptive, history 12): recall 67.8% over 28 anomaly settings, precision 100.0% when each clean batch is paired with one anomalous batch per setting.

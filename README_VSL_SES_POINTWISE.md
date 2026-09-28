# VSL / SES point-by-point measurement UI

## Behavior change
- `MEASURE VSL POINT • 1 CLICK = 1 POINT`: each click moves the BSC201 to the next configured stripe length, acquires one Andor spectrum, and appends exactly one VSL data point.
- `MEASURE SES POINT • 1 CLICK = 1 POINT`: each click moves to the next configured distance, acquires one spectrum, and appends exactly one SES data point.
- The left panel shows `Point n / total`, the measured position, and the next position.
- `STOP` stops motion/measurement without clearing already collected points.
- `CLEAR` resets the point counters and next position to the configured start.
- Demo loading and fitting remain unchanged.

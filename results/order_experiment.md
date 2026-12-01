# Order experiment: does it matter when the small fixes run?

Computer: Windows 11, Intel64 Family 6 Model 140 Stepping 1, GenuineIntel, Python 3.12.16. Same 12 starts, same seed (522), same 4 chains x 2000 rebuilds; only the order of the stages changes. Total travel in minutes (lower is better).

| Instance | Order | Travel of the start | Final travel | Seconds |
| --- | --- | ---: | ---: | ---: |
| hand_checkable | Polish first, polish after every rebuild (our method) | 329.670 | 329.670 | 3.7 |
| hand_checkable | Rebuild first, polish after every rebuild | 367.125 | 329.670 | 3.7 |
| hand_checkable | Polish first, rebuild without polishing, polish at the end | 329.670 | 329.670 | 1.8 |
| hand_checkable | Rebuild first, polish once at the end | 367.125 | 329.670 | 1.5 |
| development_small | Polish first, polish after every rebuild (our method) | 484.155 | 483.044 | 9.6 |
| development_small | Rebuild first, polish after every rebuild | 516.548 | 483.044 | 10.3 |
| development_small | Polish first, rebuild without polishing, polish at the end | 484.155 | 484.155 | 3.5 |
| development_small | Rebuild first, polish once at the end | 516.548 | 484.155 | 3.1 |
| development_medium | Polish first, polish after every rebuild (our method) | 1114.436 | 1071.159 | 30.0 |
| development_medium | Rebuild first, polish after every rebuild | 1204.584 | 1071.159 | 29.0 |
| development_medium | Polish first, rebuild without polishing, polish at the end | 1114.436 | 1071.159 | 13.0 |
| development_medium | Rebuild first, polish once at the end | 1204.584 | 1072.107 | 11.3 |
| development_large | Polish first, polish after every rebuild (our method) | 2388.686 | 2155.902 | 94.9 |
| development_large | Rebuild first, polish after every rebuild | 2585.079 | 2146.708 | 85.3 |
| development_large | Polish first, rebuild without polishing, polish at the end | 2388.686 | 2162.724 | 70.7 |
| development_large | Rebuild first, polish once at the end | 2585.079 | 2198.689 | 53.3 |

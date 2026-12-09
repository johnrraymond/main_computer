# SC08 — GS04B3D and GS04B3D1 comparative results appendix

Companion to `SC08_GS04B3D_OBJECTIVE_REPRESENTATION_FINDINGS.md`. Values rounded to six decimals (pair fractions to four decimal places). All reported aggregate arms are included; the raw original reports preserve full precision, detailed faculties, objective-specific regrets and diagnostics. Utility and population regret are lower-is-better; suffix means are differences versus AB and are calculated only over comparable recorded continuations. `Better/worse` refers to suffix population. Missing comparisons are not treated as zero effects.

## B3D — cpuResults (50 arms)

| Architecture | Utility regret | Population regret | Comparable suffixes | Better/worse | Population delta | Food delta | Energy delta | Fleet delta |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| AB | 1.878667 | 0.791667 | 24/24 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| archived-B3C-fixed-population | 1.715667 | 0.291667 | 24/24 | 1/0 | +0.041667 | +0.416667 | -0.083333 | -0.041667 |
| archived-B3C-multidomain-utility | 0.231833 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.090909 | +0.363636 |
| archived-B3C-multidomain-joint | 0.260000 | 0.625000 | 22/24 | 1/1 | +0.000000 | +0.272727 | +0.090909 | +0.409091 |
| math-utility | 0.155917 | 0.750000 | 22/24 | 0/1 | -0.045455 | +0.000000 | +0.045455 | +0.227273 |
| AB+math-utility | 0.755167 | 0.708333 | 23/24 | 0/2 | -0.086957 | +0.130435 | +0.739130 | +0.260870 |
| privileged-utility | 0.000000 | 0.791667 | 22/24 | 0/1 | -0.045455 | +0.000000 | +0.454545 | +0.227273 |
| math-additive | 1.471500 | 0.541667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.250000 | +0.250000 |
| AB+math-additive | 1.232000 | 0.625000 | 24/24 | 0/2 | -0.083333 | +0.125000 | +0.333333 | +0.250000 |
| privileged-additive | 1.285333 | 0.625000 | 23/24 | 0/1 | -0.043478 | +0.173913 | +0.260870 | +0.217391 |
| math-geometric | 1.214667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| AB+math-geometric | 1.755250 | 0.750000 | 24/24 | 0/0 | +0.000000 | +0.166667 | +0.208333 | +0.000000 |
| privileged-geometric | 1.163333 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| math-bottleneck | 1.086000 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| AB+math-bottleneck | 1.693917 | 0.750000 | 24/24 | 0/0 | +0.000000 | +0.166667 | +0.208333 | +0.000000 |
| privileged-bottleneck | 1.086000 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| math-trajectory | 1.931000 | 0.458333 | 24/24 | 1/1 | +0.000000 | +1.041667 | +0.583333 | +0.375000 |
| AB+math-trajectory | 1.389917 | 0.583333 | 24/24 | 1/2 | -0.041667 | +0.541667 | +0.458333 | +0.250000 |
| privileged-trajectory | 1.779167 | 0.541667 | 23/24 | 0/1 | -0.043478 | +1.000000 | +0.739130 | +0.391304 |
| math-minimax | 1.664417 | 0.500000 | 24/24 | 0/2 | -0.083333 | +0.291667 | +0.250000 | +0.333333 |
| AB+math-minimax | 1.253083 | 0.666667 | 24/24 | 0/2 | -0.083333 | +0.291667 | +0.500000 | +0.250000 |
| privileged-minimax | 1.429583 | 0.583333 | 23/24 | 0/1 | -0.043478 | +0.347826 | +0.260870 | +0.260870 |
| reference-geometric-scalar | 1.214667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| AB+reference-geometric-scalar | 1.755250 | 0.750000 | 24/24 | 0/0 | +0.000000 | +0.166667 | +0.208333 | +0.000000 |
| reference-geometric-pairwise | 1.187667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| AB+reference-geometric-pairwise | 1.814583 | 0.750000 | 24/24 | 0/0 | +0.000000 | +0.166667 | +0.208333 | +0.000000 |
| reference-bottleneck-probability | 1.110667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| AB+reference-bottleneck-probability | 1.693917 | 0.750000 | 24/24 | 0/0 | +0.000000 | +0.166667 | +0.208333 | +0.000000 |
| reference-additive-trajectory | 1.687000 | 0.458333 | 24/24 | 1/1 | +0.000000 | +0.833333 | +0.500000 | +0.500000 |
| AB+reference-additive-trajectory | 1.250333 | 0.625000 | 24/24 | 1/1 | +0.000000 | +0.416667 | +0.458333 | +0.291667 |
| reference-combined | 1.500833 | 0.541667 | 24/24 | 1/1 | +0.000000 | +0.583333 | +0.708333 | +0.500000 |
| AB+reference-combined | 1.250333 | 0.625000 | 24/24 | 1/1 | +0.000000 | +0.416667 | +0.458333 | +0.291667 |
| learned-AB-utility | 2.022667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.000000 | -0.125000 | +0.125000 |
| learned-AB-joint | 2.022667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.000000 | -0.125000 | +0.125000 |
| learned-math-utility | 1.540500 | 0.541667 | 24/24 | 0/1 | -0.041667 | +0.333333 | +0.375000 | +0.291667 |
| shuffled-learned-math-utility | 1.425583 | 0.750000 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.409091 | +0.181818 |
| learned-math-joint | 1.540500 | 0.541667 | 24/24 | 0/1 | -0.041667 | +0.333333 | +0.375000 | +0.291667 |
| shuffled-learned-math-joint | 1.432250 | 0.750000 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.636364 | +0.181818 |
| learned-math+utility-utility | 0.167500 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.090909 | +0.454545 |
| shuffled-learned-math+utility-utility | 1.662917 | 0.750000 | 23/24 | 0/1 | -0.043478 | +0.173913 | +0.086957 | +0.043478 |
| learned-math+utility-joint | 0.196500 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.272727 | +0.454545 |
| shuffled-learned-math+utility-joint | 1.530167 | 0.708333 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.083333 | +0.041667 |
| learned-AB+math-utility | 1.576000 | 0.458333 | 24/24 | 0/1 | -0.041667 | +0.666667 | +0.083333 | +0.291667 |
| shuffled-learned-AB+math-utility | 2.158583 | 0.750000 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.000000 | +0.125000 |
| learned-AB+math-joint | 1.571667 | 0.458333 | 24/24 | 0/1 | -0.041667 | +0.666667 | +0.083333 | +0.333333 |
| shuffled-learned-AB+math-joint | 1.992250 | 0.750000 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.000000 | +0.166667 |
| learned-AB+math+utility-utility | 0.279833 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.136364 | +0.409091 |
| shuffled-learned-AB+math+utility-utility | 1.789583 | 0.750000 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.000000 | +0.041667 |
| learned-AB+math+utility-joint | 0.282167 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.090909 | +0.454545 |
| shuffled-learned-AB+math+utility-joint | 1.903667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.000000 | +0.000000 | +0.041667 |

## B3D — matchedResults (94 arms)

| Architecture | Utility regret | Population regret | Comparable suffixes | Better/worse | Population delta | Food delta | Energy delta | Fleet delta |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| AB | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| archived-B3C-fixed-population | 1.644000 | 0.500000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | -0.250000 |
| archived-B3C-multidomain-utility | 0.074000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| archived-B3C-multidomain-joint | 0.271000 | 1.000000 | 3/4 | 1/0 | +0.333333 | +0.666667 | -0.666667 | +0.000000 |
| math-utility | 0.134000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| AB+math-utility | 1.442500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |
| privileged-utility | 0.000000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| math-additive | 1.031500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+math-additive | 1.548500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |
| privileged-additive | 0.684000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| math-geometric | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+math-geometric | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| privileged-geometric | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| math-bottleneck | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+math-bottleneck | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| privileged-bottleneck | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| math-trajectory | 2.007000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +1.250000 | +0.000000 | -0.250000 |
| AB+math-trajectory | 1.719000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | +0.250000 | +0.000000 |
| privileged-trajectory | 1.645000 | 1.000000 | 3/4 | 0/0 | +0.000000 | +1.000000 | +0.333333 | -0.333333 |
| math-minimax | 1.511500 | 1.250000 | 4/4 | 0/1 | -0.250000 | -0.250000 | -0.500000 | +0.000000 |
| AB+math-minimax | 1.548500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |
| privileged-minimax | 0.684000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| reference-geometric-scalar | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+reference-geometric-scalar | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| reference-geometric-pairwise | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+reference-geometric-pairwise | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| reference-bottleneck-probability | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+reference-bottleneck-probability | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| reference-additive-trajectory | 1.173000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| AB+reference-additive-trajectory | 2.261000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| reference-combined | 1.173000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| AB+reference-combined | 2.261000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| learned-AB-utility | 1.740000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB-joint | 1.740000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-math-utility | 0.930000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.250000 | +0.000000 |
| shuffled-learned-math-utility | 1.316000 | 1.500000 | 4/4 | 0/1 | -0.250000 | -0.250000 | -0.500000 | +0.000000 |
| learned-math-joint | 0.930000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.250000 | +0.000000 |
| shuffled-learned-math-joint | 1.316000 | 1.500000 | 4/4 | 0/1 | -0.250000 | -0.250000 | -0.500000 | +0.000000 |
| learned-math+utility-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-math+utility-utility | 1.222000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-math+utility-joint | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-math+utility-joint | 1.222000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math-utility | 1.744000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-AB+math-utility | 2.656000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math-joint | 1.410000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.750000 | +0.000000 |
| shuffled-learned-AB+math-joint | 2.656000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math+utility-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-AB+math+utility-utility | 2.486000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math+utility-joint | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-AB+math+utility-joint | 2.694000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-neural-utility | 2.019500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-neural-utility | 1.981500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| learned-neural-joint | 2.019500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-neural-joint | 1.700000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| learned-math+neural-utility | 1.523500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-math+neural-utility | 1.150000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| learned-math+neural-joint | 1.443500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-math+neural-joint | 1.358000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math+neural-utility | 1.483500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-AB+math+neural-utility | 2.788000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -1.750000 | +0.000000 |
| learned-AB+math+neural-joint | 1.483500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-AB+math+neural-joint | 2.348000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-full-utility | 0.618500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| shuffled-learned-full-utility | 2.386000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| neural-shuffled-learned-full-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| learned-full-joint | 0.618500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| shuffled-learned-full-joint | 2.386000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| neural-shuffled-learned-full-joint | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| neural-LoRA-combined | 1.672000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+neural-LoRA-combined | 2.156500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| neural-geometric-scalar | 1.918000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -1.000000 | -0.250000 |
| AB+neural-geometric-scalar | 2.196500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| neural-geometric-pairwise | 2.963500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+neural-geometric-pairwise | 2.378500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | -0.500000 |
| neural-bottleneck-probability | 1.741000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | -0.250000 |
| AB+neural-bottleneck-probability | 1.786000 | 1.500000 | 4/4 | 0/1 | -0.250000 | -0.250000 | -0.500000 | +0.000000 |
| neural-additive-trajectory | 2.194000 | 1.500000 | 4/4 | 0/0 | +0.000000 | -0.250000 | -1.750000 | -0.750000 |
| AB+neural-additive-trajectory | 2.982000 | 1.500000 | 4/4 | 0/0 | +0.000000 | -0.250000 | -2.000000 | -0.500000 |
| neural-Wide-blend | 2.069000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | -0.250000 |
| neural-complementary | 1.686000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| AB+neural-Wide-blend | 2.160000 | 1.500000 | 4/4 | 0/1 | -0.250000 | -0.500000 | -0.750000 | -0.500000 |
| AB+neural-complementary | 1.734500 | 0.750000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | +0.000000 |
| math+neural-utility | 0.819000 | 1.000000 | 3/4 | 1/0 | +0.333333 | +0.666667 | -0.666667 | -0.333333 |
| AB+math+neural-utility | 1.492000 | 1.500000 | 4/4 | 0/1 | -0.250000 | -0.250000 | -0.500000 | -0.250000 |
| math+neural-additive | 1.599000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | -0.250000 |
| AB+math+neural-additive | 1.599000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | -0.250000 |
| math+neural-geometric | 1.686000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| AB+math+neural-geometric | 1.734500 | 0.750000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | +0.000000 |
| math+neural-bottleneck | 1.686000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| AB+math+neural-bottleneck | 1.734500 | 0.750000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | +0.000000 |
| math+neural-trajectory | 1.714000 | 0.500000 | 4/4 | 2/1 | +0.250000 | +0.750000 | +0.000000 | +0.000000 |
| AB+math+neural-trajectory | 1.683500 | 0.250000 | 4/4 | 2/1 | +0.250000 | +0.750000 | -0.500000 | -0.250000 |
| math+neural-minimax | 1.599000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | -0.250000 |
| AB+math+neural-minimax | 1.599000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | -0.250000 |

## B3D — cpuBySeed

| Architecture | Seed 11 utility regret | Seed 11 population regret | Seed 12 utility regret | Seed 12 population regret |
| --- | ---: | ---: | ---: | ---: |
| AB | 2.135333 | 0.750000 | 1.622000 | 0.833333 |
| archived-B3C-fixed-population | 2.088500 | 0.333333 | 1.342833 | 0.250000 |
| archived-B3C-multidomain-utility | 0.200500 | 0.666667 | 0.263167 | 0.750000 |
| archived-B3C-multidomain-joint | 0.266167 | 0.500000 | 0.253833 | 0.750000 |
| math-utility | 0.059833 | 0.666667 | 0.252000 | 0.833333 |
| AB+math-utility | 0.935000 | 0.583333 | 0.575333 | 0.833333 |
| privileged-utility | 0.000000 | 0.750000 | 0.000000 | 0.833333 |
| math-additive | 1.648500 | 0.666667 | 1.294500 | 0.416667 |
| AB+math-additive | 1.233000 | 0.583333 | 1.231000 | 0.666667 |
| privileged-additive | 1.412667 | 0.750000 | 1.158000 | 0.500000 |
| math-geometric | 1.144667 | 0.750000 | 1.284667 | 0.833333 |
| AB+math-geometric | 1.941833 | 0.666667 | 1.568667 | 0.833333 |
| privileged-geometric | 1.042000 | 0.750000 | 1.284667 | 0.833333 |
| math-bottleneck | 1.072667 | 0.750000 | 1.099333 | 0.833333 |
| AB+math-bottleneck | 1.819167 | 0.666667 | 1.568667 | 0.833333 |
| privileged-bottleneck | 1.072667 | 0.750000 | 1.099333 | 0.833333 |
| math-trajectory | 1.638000 | 0.416667 | 2.224000 | 0.500000 |
| AB+math-trajectory | 1.557167 | 0.333333 | 1.222667 | 0.833333 |
| privileged-trajectory | 1.414667 | 0.416667 | 2.143667 | 0.666667 |
| math-minimax | 1.702500 | 0.666667 | 1.626333 | 0.333333 |
| AB+math-minimax | 1.329000 | 0.583333 | 1.177167 | 0.750000 |
| privileged-minimax | 1.466667 | 0.750000 | 1.392500 | 0.416667 |
| reference-geometric-scalar | 1.144667 | 0.750000 | 1.284667 | 0.833333 |
| AB+reference-geometric-scalar | 1.941833 | 0.666667 | 1.568667 | 0.833333 |
| reference-geometric-pairwise | 1.072667 | 0.750000 | 1.302667 | 0.833333 |
| AB+reference-geometric-pairwise | 2.060500 | 0.666667 | 1.568667 | 0.833333 |
| reference-bottleneck-probability | 1.072667 | 0.750000 | 1.148667 | 0.833333 |
| AB+reference-bottleneck-probability | 1.819167 | 0.666667 | 1.568667 | 0.833333 |
| reference-additive-trajectory | 1.798167 | 0.166667 | 1.575833 | 0.750000 |
| AB+reference-additive-trajectory | 1.557167 | 0.333333 | 0.943500 | 0.916667 |
| reference-combined | 1.602500 | 0.333333 | 1.399167 | 0.750000 |
| AB+reference-combined | 1.557167 | 0.333333 | 0.943500 | 0.916667 |
| learned-AB-utility | 2.135333 | 0.750000 | 1.910000 | 0.833333 |
| learned-AB-joint | 2.135333 | 0.750000 | 1.910000 | 0.833333 |
| learned-math-utility | 1.648500 | 0.666667 | 1.432500 | 0.416667 |
| shuffled-learned-math-utility | 1.213833 | 0.666667 | 1.637333 | 0.833333 |
| learned-math-joint | 1.648500 | 0.666667 | 1.432500 | 0.416667 |
| shuffled-learned-math-joint | 1.227167 | 0.666667 | 1.637333 | 0.833333 |
| learned-math+utility-utility | 0.055167 | 0.666667 | 0.279833 | 0.750000 |
| shuffled-learned-math+utility-utility | 1.735167 | 0.666667 | 1.590667 | 0.833333 |
| learned-math+utility-joint | 0.055167 | 0.666667 | 0.337833 | 0.750000 |
| shuffled-learned-math+utility-joint | 1.469667 | 0.583333 | 1.590667 | 0.833333 |
| learned-AB+math-utility | 1.576833 | 0.500000 | 1.575167 | 0.416667 |
| shuffled-learned-AB+math-utility | 1.930500 | 0.666667 | 2.386667 | 0.833333 |
| learned-AB+math-joint | 1.568167 | 0.500000 | 1.575167 | 0.416667 |
| shuffled-learned-AB+math-joint | 1.651833 | 0.666667 | 2.332667 | 0.833333 |
| learned-AB+math+utility-utility | 0.246500 | 0.666667 | 0.313167 | 0.750000 |
| shuffled-learned-AB+math+utility-utility | 1.685833 | 0.666667 | 1.893333 | 0.833333 |
| learned-AB+math+utility-joint | 0.235833 | 0.666667 | 0.328500 | 0.750000 |
| shuffled-learned-AB+math+utility-joint | 1.860667 | 0.750000 | 1.946667 | 0.833333 |

## B3D — matchedBySeed

| Architecture | Seed 11 utility regret | Seed 11 population regret | Seed 12 utility regret | Seed 12 population regret |
| --- | ---: | ---: | ---: | ---: |
| AB | 1.876000 | 2.500000 | 2.413000 | 1.000000 |
| archived-B3C-fixed-population | 2.389000 | 1.000000 | 0.899000 | 0.000000 |
| archived-B3C-multidomain-utility | 0.108000 | 2.500000 | 0.040000 | 0.500000 |
| archived-B3C-multidomain-joint | 0.502000 | 1.500000 | 0.040000 | 0.500000 |
| math-utility | 0.228000 | 2.500000 | 0.040000 | 0.500000 |
| AB+math-utility | 1.876000 | 2.500000 | 1.009000 | 1.000000 |
| privileged-utility | 0.000000 | 2.500000 | 0.000000 | 0.500000 |
| math-additive | 1.367000 | 2.000000 | 0.696000 | 0.500000 |
| AB+math-additive | 2.088000 | 2.500000 | 1.009000 | 1.000000 |
| privileged-additive | 0.672000 | 2.500000 | 0.696000 | 0.500000 |
| math-geometric | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| AB+math-geometric | 1.876000 | 2.500000 | 2.413000 | 1.000000 |
| privileged-geometric | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| math-bottleneck | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| AB+math-bottleneck | 1.876000 | 2.500000 | 2.413000 | 1.000000 |
| privileged-bottleneck | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| math-trajectory | 1.850000 | 1.500000 | 2.164000 | 0.500000 |
| AB+math-trajectory | 2.429000 | 1.000000 | 1.009000 | 1.000000 |
| privileged-trajectory | 1.126000 | 1.500000 | 2.164000 | 0.500000 |
| math-minimax | 1.367000 | 2.000000 | 1.656000 | 0.500000 |
| AB+math-minimax | 2.088000 | 2.500000 | 1.009000 | 1.000000 |
| privileged-minimax | 0.672000 | 2.500000 | 0.696000 | 0.500000 |
| reference-geometric-scalar | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| AB+reference-geometric-scalar | 1.876000 | 2.500000 | 2.413000 | 1.000000 |
| reference-geometric-pairwise | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| AB+reference-geometric-pairwise | 1.876000 | 2.500000 | 2.413000 | 1.000000 |
| reference-bottleneck-probability | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| AB+reference-bottleneck-probability | 1.876000 | 2.500000 | 2.413000 | 1.000000 |
| reference-additive-trajectory | 1.853000 | 1.000000 | 0.493000 | 1.000000 |
| AB+reference-additive-trajectory | 2.429000 | 1.000000 | 2.093000 | 1.000000 |
| reference-combined | 1.853000 | 1.000000 | 0.493000 | 1.000000 |
| AB+reference-combined | 2.429000 | 1.000000 | 2.093000 | 1.000000 |
| learned-AB-utility | 1.876000 | 2.500000 | 1.604000 | 0.500000 |
| learned-AB-joint | 1.876000 | 2.500000 | 1.604000 | 0.500000 |
| learned-math-utility | 1.367000 | 2.000000 | 0.493000 | 1.000000 |
| shuffled-learned-math-utility | 1.472000 | 2.500000 | 1.160000 | 0.500000 |
| learned-math-joint | 1.367000 | 2.000000 | 0.493000 | 1.000000 |
| shuffled-learned-math-joint | 1.472000 | 2.500000 | 1.160000 | 0.500000 |
| learned-math+utility-utility | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-math+utility-utility | 0.948000 | 2.500000 | 1.496000 | 0.500000 |
| learned-math+utility-joint | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-math+utility-joint | 0.948000 | 2.500000 | 1.496000 | 0.500000 |
| learned-AB+math-utility | 2.032000 | 2.500000 | 1.456000 | 0.500000 |
| shuffled-learned-AB+math-utility | 1.916000 | 2.500000 | 3.396000 | 0.500000 |
| learned-AB+math-joint | 1.364000 | 2.500000 | 1.456000 | 0.500000 |
| shuffled-learned-AB+math-joint | 1.916000 | 2.500000 | 3.396000 | 0.500000 |
| learned-AB+math+utility-utility | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-AB+math+utility-utility | 1.992000 | 2.500000 | 2.980000 | 0.500000 |
| learned-AB+math+utility-joint | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-AB+math+utility-joint | 1.992000 | 2.500000 | 3.396000 | 0.500000 |
| learned-neural-utility | 2.035000 | 2.000000 | 2.004000 | 0.500000 |
| shuffled-learned-neural-utility | 2.611000 | 2.000000 | 1.352000 | 0.500000 |
| learned-neural-joint | 2.035000 | 2.000000 | 2.004000 | 0.500000 |
| shuffled-learned-neural-joint | 2.048000 | 2.500000 | 1.352000 | 0.500000 |
| learned-math+neural-utility | 2.087000 | 2.000000 | 0.960000 | 0.500000 |
| shuffled-learned-math+neural-utility | 1.472000 | 2.500000 | 0.828000 | 0.500000 |
| learned-math+neural-joint | 2.087000 | 2.000000 | 0.800000 | 0.500000 |
| shuffled-learned-math+neural-joint | 1.472000 | 2.500000 | 1.244000 | 0.500000 |
| learned-AB+math+neural-utility | 2.087000 | 2.000000 | 0.880000 | 0.500000 |
| shuffled-learned-AB+math+neural-utility | 2.796000 | 2.500000 | 2.780000 | 0.500000 |
| learned-AB+math+neural-joint | 2.087000 | 2.000000 | 0.880000 | 0.500000 |
| shuffled-learned-AB+math+neural-joint | 1.916000 | 2.500000 | 2.780000 | 0.500000 |
| learned-full-utility | 1.197000 | 1.000000 | 0.040000 | 0.500000 |
| shuffled-learned-full-utility | 1.992000 | 2.500000 | 2.780000 | 0.500000 |
| neural-shuffled-learned-full-utility | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| learned-full-joint | 1.197000 | 1.000000 | 0.040000 | 0.500000 |
| shuffled-learned-full-joint | 1.992000 | 2.500000 | 2.780000 | 0.500000 |
| neural-shuffled-learned-full-joint | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| neural-LoRA-combined | 1.500000 | 2.500000 | 1.844000 | 0.500000 |
| AB+neural-LoRA-combined | 2.309000 | 1.000000 | 2.004000 | 0.500000 |
| neural-geometric-scalar | 2.128000 | 2.500000 | 1.708000 | 0.500000 |
| AB+neural-geometric-scalar | 2.389000 | 1.000000 | 2.004000 | 0.500000 |
| neural-geometric-pairwise | 2.691000 | 2.000000 | 3.236000 | 0.500000 |
| AB+neural-geometric-pairwise | 3.005000 | 1.000000 | 1.752000 | 0.500000 |
| neural-bottleneck-probability | 1.998000 | 1.500000 | 1.484000 | 0.500000 |
| AB+neural-bottleneck-probability | 2.492000 | 2.500000 | 1.080000 | 0.500000 |
| neural-additive-trajectory | 3.452000 | 2.500000 | 0.936000 | 0.500000 |
| AB+neural-additive-trajectory | 3.452000 | 2.500000 | 2.512000 | 0.500000 |
| neural-Wide-blend | 2.574000 | 1.500000 | 1.564000 | 0.500000 |
| neural-complementary | 2.464000 | 2.500000 | 0.908000 | 0.500000 |
| AB+neural-Wide-blend | 3.212000 | 2.500000 | 1.108000 | 0.500000 |
| AB+neural-complementary | 2.389000 | 1.000000 | 1.080000 | 0.500000 |
| math+neural-utility | 0.730000 | 1.500000 | 0.908000 | 0.500000 |
| AB+math+neural-utility | 1.876000 | 2.500000 | 1.108000 | 0.500000 |
| math+neural-additive | 2.090000 | 1.500000 | 1.108000 | 0.500000 |
| AB+math+neural-additive | 2.090000 | 1.500000 | 1.108000 | 0.500000 |
| math+neural-geometric | 2.464000 | 2.500000 | 0.908000 | 0.500000 |
| AB+math+neural-geometric | 2.389000 | 1.000000 | 1.080000 | 0.500000 |
| math+neural-bottleneck | 2.464000 | 2.500000 | 0.908000 | 0.500000 |
| AB+math+neural-bottleneck | 2.389000 | 1.000000 | 1.080000 | 0.500000 |
| math+neural-trajectory | 2.259000 | 0.000000 | 1.169000 | 1.000000 |
| AB+math+neural-trajectory | 2.259000 | 0.000000 | 1.108000 | 0.500000 |
| math+neural-minimax | 2.090000 | 1.500000 | 1.108000 | 0.500000 |
| AB+math+neural-minimax | 2.090000 | 1.500000 | 1.108000 | 0.500000 |

## B3D — representation summary

| Probe | Readout | Informative positions | Mean pair accuracy | Mean domain regret |
| --- | --- | ---: | ---: | ---: |
| geometric-scalar | math | 0 | undefined | 0.000000 |
| geometric-scalar | Wide | 0 | undefined | 0.000000 |
| geometric-scalar | AB | 0 | undefined | 0.000000 |
| geometric-scalar | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| geometric-pairwise | math | 0 | undefined | 0.000000 |
| geometric-pairwise | Wide | 0 | undefined | 0.000000 |
| geometric-pairwise | AB | 0 | undefined | 0.000000 |
| geometric-pairwise | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| bottleneck-probability | math | 0 | undefined | 0.000000 |
| bottleneck-probability | Wide | 0 | undefined | 0.000000 |
| bottleneck-probability | AB | 0 | undefined | 0.000000 |
| bottleneck-probability | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| additive-trajectory | math | 4 | 0.914765 | 0.031250 |
| additive-trajectory | Wide | 4 | 0.500384 | 0.781250 |
| additive-trajectory | AB | 4 | 0.483387 | 0.531250 |
| additive-trajectory | WideVsIdenticalForecast | 4 | 0.489795 | 0.656250 |

## B3D — per-position readout accuracy

| Position | Probe | Readout | Informative pairs | Pair accuracy | Selected domain regret |
| --- | --- | --- | ---: | ---: | ---: |
| 62027011-AB-t03 | geometric-scalar | math | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | geometric-scalar | Wide | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | geometric-scalar | AB | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | geometric-scalar | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | geometric-pairwise | math | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | geometric-pairwise | Wide | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | geometric-pairwise | AB | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | geometric-pairwise | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | bottleneck-probability | math | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | bottleneck-probability | Wide | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | bottleneck-probability | AB | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | bottleneck-probability | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027011-AB-t03 | additive-trajectory | math | 1158 | 0.984888 | 0.000000 |
| 62027011-AB-t03 | additive-trajectory | Wide | 1158 | 0.525043 | 0.875000 |
| 62027011-AB-t03 | additive-trajectory | AB | 1158 | 0.387306 | 0.625000 |
| 62027011-AB-t03 | additive-trajectory | WideVsIdenticalForecast | 1370 | 0.531387 | 0.687500 |
| 62027011-learned-forecast-t03 | geometric-scalar | math | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-scalar | Wide | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-scalar | AB | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-scalar | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | math | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | Wide | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | AB | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | math | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | Wide | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | AB | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027011-learned-forecast-t03 | additive-trajectory | math | 805 | 0.948447 | 0.000000 |
| 62027011-learned-forecast-t03 | additive-trajectory | Wide | 805 | 0.339130 | 1.000000 |
| 62027011-learned-forecast-t03 | additive-trajectory | AB | 805 | 0.513665 | 0.625000 |
| 62027011-learned-forecast-t03 | additive-trajectory | WideVsIdenticalForecast | 808 | 0.327970 | 1.000000 |
| 62027012-AB-t03 | geometric-scalar | math | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | geometric-scalar | Wide | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | geometric-scalar | AB | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | geometric-scalar | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | geometric-pairwise | math | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | geometric-pairwise | Wide | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | geometric-pairwise | AB | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | geometric-pairwise | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | bottleneck-probability | math | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | bottleneck-probability | Wide | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | bottleneck-probability | AB | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | bottleneck-probability | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027012-AB-t03 | additive-trajectory | math | 996 | 0.860442 | 0.125000 |
| 62027012-AB-t03 | additive-trajectory | Wide | 996 | 0.441767 | 0.500000 |
| 62027012-AB-t03 | additive-trajectory | AB | 996 | 0.485944 | 0.625000 |
| 62027012-AB-t03 | additive-trajectory | WideVsIdenticalForecast | 994 | 0.399396 | 0.437500 |
| 62027012-learned-forecast-t03 | geometric-scalar | math | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-scalar | Wide | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-scalar | AB | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-scalar | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | math | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | Wide | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | AB | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | math | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | Wide | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | AB | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | WideVsIdenticalForecast | 0 | undefined | 0.000000 |
| 62027012-learned-forecast-t03 | additive-trajectory | math | 772 | 0.865285 | 0.000000 |
| 62027012-learned-forecast-t03 | additive-trajectory | Wide | 772 | 0.695596 | 0.750000 |
| 62027012-learned-forecast-t03 | additive-trajectory | AB | 772 | 0.546632 | 0.250000 |
| 62027012-learned-forecast-t03 | additive-trajectory | WideVsIdenticalForecast | 938 | 0.700426 | 0.500000 |

## B3D1 — cpuResults (52 arms)

| Architecture | Utility regret | Population regret | Comparable suffixes | Better/worse | Population delta | Food delta | Energy delta | Fleet delta |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| AB | 1.878667 | 0.791667 | 24/24 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| archived-B3C-fixed-population | 1.715667 | 0.291667 | 24/24 | 1/0 | +0.041667 | +0.416667 | -0.083333 | -0.041667 |
| archived-B3C-multidomain-utility | 0.231833 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.090909 | +0.363636 |
| archived-B3C-multidomain-joint | 0.260000 | 0.625000 | 22/24 | 1/1 | +0.000000 | +0.272727 | +0.090909 | +0.409091 |
| archived-B3C-original-math-geometric | 1.214667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| archived-B3C-original-math-bottleneck | 1.086000 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| math-utility | 0.155917 | 0.750000 | 22/24 | 0/1 | -0.045455 | +0.000000 | +0.045455 | +0.227273 |
| AB+math-utility | 0.755167 | 0.708333 | 23/24 | 0/2 | -0.086957 | +0.130435 | +0.739130 | +0.260870 |
| privileged-utility | 0.000000 | 0.791667 | 22/24 | 0/1 | -0.045455 | +0.000000 | +0.454545 | +0.227273 |
| math-additive | 1.471500 | 0.541667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.250000 | +0.250000 |
| AB+math-additive | 1.232000 | 0.625000 | 24/24 | 0/2 | -0.083333 | +0.125000 | +0.333333 | +0.250000 |
| privileged-additive | 1.285333 | 0.625000 | 23/24 | 0/1 | -0.043478 | +0.173913 | +0.260870 | +0.217391 |
| math-geometric | 2.056917 | 0.250000 | 24/24 | 2/1 | +0.041667 | +1.041667 | +0.458333 | +0.291667 |
| AB+math-geometric | 1.389917 | 0.583333 | 24/24 | 1/2 | -0.041667 | +0.541667 | +0.458333 | +0.250000 |
| privileged-geometric | 1.874250 | 0.416667 | 24/24 | 1/1 | +0.000000 | +0.958333 | +0.541667 | +0.291667 |
| math-bottleneck | 2.024583 | 0.250000 | 24/24 | 2/1 | +0.041667 | +1.041667 | +0.625000 | +0.291667 |
| AB+math-bottleneck | 1.372500 | 0.541667 | 24/24 | 1/1 | +0.000000 | +0.583333 | +0.458333 | +0.250000 |
| privileged-bottleneck | 1.893667 | 0.291667 | 24/24 | 1/1 | +0.000000 | +1.041667 | +0.416667 | +0.250000 |
| math-trajectory | 1.931000 | 0.458333 | 24/24 | 1/1 | +0.000000 | +1.041667 | +0.583333 | +0.375000 |
| AB+math-trajectory | 1.389917 | 0.583333 | 24/24 | 1/2 | -0.041667 | +0.541667 | +0.458333 | +0.250000 |
| privileged-trajectory | 1.779167 | 0.541667 | 23/24 | 0/1 | -0.043478 | +1.000000 | +0.739130 | +0.391304 |
| math-minimax | 1.664417 | 0.500000 | 24/24 | 0/2 | -0.083333 | +0.291667 | +0.250000 | +0.333333 |
| AB+math-minimax | 1.253083 | 0.666667 | 24/24 | 0/2 | -0.083333 | +0.291667 | +0.500000 | +0.250000 |
| privileged-minimax | 1.429583 | 0.583333 | 23/24 | 0/1 | -0.043478 | +0.347826 | +0.260870 | +0.260870 |
| reference-geometric-scalar | 2.056917 | 0.250000 | 24/24 | 2/1 | +0.041667 | +1.041667 | +0.458333 | +0.291667 |
| AB+reference-geometric-scalar | 1.389917 | 0.583333 | 24/24 | 1/2 | -0.041667 | +0.541667 | +0.458333 | +0.250000 |
| reference-geometric-pairwise | 1.558083 | 0.333333 | 24/24 | 1/1 | +0.000000 | +0.666667 | +0.083333 | +0.458333 |
| AB+reference-geometric-pairwise | 1.343000 | 0.625000 | 24/24 | 1/1 | +0.000000 | +0.416667 | +0.458333 | +0.291667 |
| reference-bottleneck-probability | 1.558083 | 0.333333 | 24/24 | 1/1 | +0.000000 | +0.666667 | +0.083333 | +0.458333 |
| AB+reference-bottleneck-probability | 1.343000 | 0.625000 | 24/24 | 1/1 | +0.000000 | +0.416667 | +0.458333 | +0.291667 |
| reference-additive-trajectory | 1.687000 | 0.458333 | 24/24 | 1/1 | +0.000000 | +0.833333 | +0.500000 | +0.500000 |
| AB+reference-additive-trajectory | 1.250333 | 0.625000 | 24/24 | 1/1 | +0.000000 | +0.416667 | +0.458333 | +0.291667 |
| reference-combined | 1.919167 | 0.375000 | 24/24 | 1/1 | +0.000000 | +0.916667 | +0.166667 | +0.458333 |
| AB+reference-combined | 1.226583 | 0.583333 | 24/24 | 1/1 | +0.000000 | +0.416667 | +0.458333 | +0.291667 |
| learned-AB-utility | 2.022667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.000000 | -0.125000 | +0.125000 |
| learned-AB-joint | 2.022667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.000000 | -0.125000 | +0.125000 |
| learned-math-utility | 1.660750 | 0.500000 | 24/24 | 0/1 | -0.041667 | +0.666667 | +0.375000 | +0.333333 |
| shuffled-learned-math-utility | 1.606667 | 0.791667 | 22/24 | 0/1 | -0.045455 | +0.136364 | +0.181818 | +0.181818 |
| learned-math-joint | 1.660750 | 0.500000 | 24/24 | 0/1 | -0.041667 | +0.666667 | +0.375000 | +0.333333 |
| shuffled-learned-math-joint | 1.628583 | 0.750000 | 23/24 | 0/1 | -0.043478 | +0.173913 | +0.217391 | +0.173913 |
| learned-math+utility-utility | 0.171500 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.090909 | +0.454545 |
| shuffled-learned-math+utility-utility | 1.768917 | 0.750000 | 23/24 | 0/1 | -0.043478 | +0.173913 | +0.217391 | +0.043478 |
| learned-math+utility-joint | 0.275083 | 0.666667 | 23/24 | 0/1 | -0.043478 | +0.173913 | +0.260870 | +0.434783 |
| shuffled-learned-math+utility-joint | 1.812083 | 0.666667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.000000 | +0.041667 |
| learned-AB+math-utility | 1.699417 | 0.500000 | 24/24 | 0/1 | -0.041667 | +0.750000 | +0.125000 | +0.333333 |
| shuffled-learned-AB+math-utility | 2.096917 | 0.750000 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.000000 | +0.166667 |
| learned-AB+math-joint | 1.667333 | 0.458333 | 24/24 | 0/1 | -0.041667 | +0.666667 | +0.125000 | +0.291667 |
| shuffled-learned-AB+math-joint | 2.171667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.000000 | -0.041667 | +0.125000 |
| learned-AB+math+utility-utility | 0.290667 | 0.625000 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.136364 | +0.409091 |
| shuffled-learned-AB+math+utility-utility | 1.923250 | 0.750000 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.041667 | +0.041667 |
| learned-AB+math+utility-joint | 0.336750 | 0.666667 | 23/24 | 0/1 | -0.043478 | +0.173913 | +0.086957 | +0.434783 |
| shuffled-learned-AB+math+utility-joint | 1.865917 | 0.750000 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.041667 | +0.041667 |

## B3D1 — matchedResults (96 arms)

| Architecture | Utility regret | Population regret | Comparable suffixes | Better/worse | Population delta | Food delta | Energy delta | Fleet delta |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| AB | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| archived-B3C-fixed-population | 1.644000 | 0.500000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | -0.250000 |
| archived-B3C-multidomain-utility | 0.074000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| archived-B3C-multidomain-joint | 0.271000 | 1.000000 | 3/4 | 1/0 | +0.333333 | +0.666667 | -0.666667 | +0.000000 |
| archived-B3C-original-math-geometric | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| archived-B3C-original-math-bottleneck | 1.658000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| math-utility | 0.134000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| AB+math-utility | 1.442500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |
| privileged-utility | 0.000000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| math-additive | 1.031500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| AB+math-additive | 1.548500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |
| privileged-additive | 0.684000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| math-geometric | 2.539500 | 0.250000 | 4/4 | 2/0 | +0.500000 | +1.750000 | +0.250000 | -0.250000 |
| AB+math-geometric | 1.719000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | +0.250000 | +0.000000 |
| privileged-geometric | 2.523500 | 0.250000 | 4/4 | 1/0 | +0.250000 | +1.250000 | +0.250000 | -0.250000 |
| math-bottleneck | 2.539500 | 0.250000 | 4/4 | 2/0 | +0.500000 | +1.750000 | +0.250000 | -0.250000 |
| AB+math-bottleneck | 1.614500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| privileged-bottleneck | 2.523500 | 0.250000 | 4/4 | 1/0 | +0.250000 | +1.250000 | +0.250000 | -0.250000 |
| math-trajectory | 2.007000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +1.250000 | +0.000000 | -0.250000 |
| AB+math-trajectory | 1.719000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | +0.250000 | +0.000000 |
| privileged-trajectory | 1.645000 | 1.000000 | 3/4 | 0/0 | +0.000000 | +1.000000 | +0.333333 | -0.333333 |
| math-minimax | 1.511500 | 1.250000 | 4/4 | 0/1 | -0.250000 | -0.250000 | -0.500000 | +0.000000 |
| AB+math-minimax | 1.548500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |
| privileged-minimax | 0.684000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| reference-geometric-scalar | 2.539500 | 0.250000 | 4/4 | 2/0 | +0.500000 | +1.750000 | +0.250000 | -0.250000 |
| AB+reference-geometric-scalar | 1.719000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | +0.250000 | +0.000000 |
| reference-geometric-pairwise | 1.362500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| AB+reference-geometric-pairwise | 2.261000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| reference-bottleneck-probability | 1.362500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| AB+reference-bottleneck-probability | 2.261000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| reference-additive-trajectory | 1.173000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| AB+reference-additive-trajectory | 2.261000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| reference-combined | 1.819500 | 1.250000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.000000 | +0.000000 |
| AB+reference-combined | 1.614500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| learned-AB-utility | 1.740000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB-joint | 1.740000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-math-utility | 1.764000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.750000 | +0.000000 | -0.250000 |
| shuffled-learned-math-utility | 1.438000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-math-joint | 0.928500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| shuffled-learned-math-joint | 1.438000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-math+utility-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-math+utility-utility | 1.122000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-math+utility-joint | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-math+utility-joint | 1.122000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math-utility | 1.410000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.750000 | +0.000000 |
| shuffled-learned-AB+math-utility | 2.656000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math-joint | 1.410000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.750000 | +0.000000 |
| shuffled-learned-AB+math-joint | 2.656000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math+utility-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-AB+math+utility-utility | 2.654000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math+utility-joint | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| shuffled-learned-AB+math+utility-joint | 2.694000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-neural-utility | 2.821000 | 2.000000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-neural-utility | 2.293500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -1.750000 | -0.250000 |
| learned-neural-joint | 2.493000 | 2.000000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-neural-joint | 2.293500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -1.750000 | -0.250000 |
| learned-math+neural-utility | 1.380500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | -0.250000 |
| shuffled-learned-math+neural-utility | 1.920000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-math+neural-joint | 1.331000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| shuffled-learned-math+neural-joint | 1.920000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math+neural-utility | 1.123500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-AB+math+neural-utility | 2.328000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-AB+math+neural-joint | 1.411500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| shuffled-learned-AB+math+neural-joint | 2.328000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| learned-full-utility | 0.618500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| shuffled-learned-full-utility | 2.636000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| neural-shuffled-learned-full-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| learned-full-joint | 0.998500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| shuffled-learned-full-joint | 2.636000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| neural-shuffled-learned-full-joint | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| neural-LoRA-combined | 1.620000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | -0.333333 |
| AB+neural-LoRA-combined | 2.042500 | 0.750000 | 4/4 | 1/1 | +0.000000 | +0.250000 | -0.500000 | +0.000000 |
| neural-geometric-scalar | 1.630500 | 0.750000 | 3/4 | 1/0 | +0.333333 | +0.666667 | -0.666667 | +0.000000 |
| AB+neural-geometric-scalar | 1.733500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| neural-geometric-pairwise | 2.962000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -1.000000 | +0.000000 |
| AB+neural-geometric-pairwise | 3.216000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -1.000000 | +0.000000 |
| neural-bottleneck-probability | 2.776500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.250000 | +0.000000 |
| AB+neural-bottleneck-probability | 2.336500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| neural-additive-trajectory | 2.194000 | 1.500000 | 4/4 | 0/0 | +0.000000 | -0.250000 | -1.750000 | -0.750000 |
| AB+neural-additive-trajectory | 2.982000 | 1.500000 | 4/4 | 0/0 | +0.000000 | -0.250000 | -2.000000 | -0.500000 |
| neural-Wide-blend | 2.524500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -1.250000 | -0.250000 |
| neural-complementary | 1.536500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | -0.250000 |
| AB+neural-Wide-blend | 2.472500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| AB+neural-complementary | 2.931000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.000000 | +0.000000 |
| math+neural-utility | 1.179000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | -0.250000 |
| AB+math+neural-utility | 1.242000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| math+neural-additive | 1.425000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.000000 | -0.250000 |
| AB+math+neural-additive | 1.770500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |
| math+neural-geometric | 2.316000 | 0.500000 | 4/4 | 2/0 | +0.500000 | +1.000000 | +0.000000 | +0.000000 |
| AB+math+neural-geometric | 1.836500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| math+neural-bottleneck | 1.956000 | 0.500000 | 4/4 | 2/0 | +0.500000 | +1.000000 | +0.000000 | -0.250000 |
| AB+math+neural-bottleneck | 1.836500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| math+neural-trajectory | 1.956000 | 0.500000 | 4/4 | 2/0 | +0.500000 | +1.000000 | +0.000000 | -0.250000 |
| AB+math+neural-trajectory | 1.941000 | 1.000000 | 4/4 | 1/1 | +0.000000 | +0.250000 | +0.250000 | +0.000000 |
| math+neural-minimax | 1.031000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.000000 | +0.000000 |
| AB+math+neural-minimax | 1.770500 | 1.750000 | 4/4 | 0/1 | -0.250000 | -0.250000 | +0.250000 | +0.000000 |

## B3D1 — cpuBySeed

| Architecture | Seed 11 utility regret | Seed 11 population regret | Seed 12 utility regret | Seed 12 population regret |
| --- | ---: | ---: | ---: | ---: |
| AB | 2.135333 | 0.750000 | 1.622000 | 0.833333 |
| archived-B3C-fixed-population | 2.088500 | 0.333333 | 1.342833 | 0.250000 |
| archived-B3C-multidomain-utility | 0.200500 | 0.666667 | 0.263167 | 0.750000 |
| archived-B3C-multidomain-joint | 0.266167 | 0.500000 | 0.253833 | 0.750000 |
| archived-B3C-original-math-geometric | 1.144667 | 0.750000 | 1.284667 | 0.833333 |
| archived-B3C-original-math-bottleneck | 1.072667 | 0.750000 | 1.099333 | 0.833333 |
| math-utility | 0.059833 | 0.666667 | 0.252000 | 0.833333 |
| AB+math-utility | 0.935000 | 0.583333 | 0.575333 | 0.833333 |
| privileged-utility | 0.000000 | 0.750000 | 0.000000 | 0.833333 |
| math-additive | 1.648500 | 0.666667 | 1.294500 | 0.416667 |
| AB+math-additive | 1.233000 | 0.583333 | 1.231000 | 0.666667 |
| privileged-additive | 1.412667 | 0.750000 | 1.158000 | 0.500000 |
| math-geometric | 1.815500 | 0.166667 | 2.298333 | 0.333333 |
| AB+math-geometric | 1.557167 | 0.333333 | 1.222667 | 0.833333 |
| privileged-geometric | 1.707500 | 0.166667 | 2.041000 | 0.666667 |
| math-bottleneck | 1.815500 | 0.166667 | 2.233667 | 0.333333 |
| AB+math-bottleneck | 1.557167 | 0.333333 | 1.187833 | 0.750000 |
| privileged-bottleneck | 1.707500 | 0.166667 | 2.079833 | 0.416667 |
| math-trajectory | 1.638000 | 0.416667 | 2.224000 | 0.500000 |
| AB+math-trajectory | 1.557167 | 0.333333 | 1.222667 | 0.833333 |
| privileged-trajectory | 1.414667 | 0.416667 | 2.143667 | 0.666667 |
| math-minimax | 1.702500 | 0.666667 | 1.626333 | 0.333333 |
| AB+math-minimax | 1.329000 | 0.583333 | 1.177167 | 0.750000 |
| privileged-minimax | 1.466667 | 0.750000 | 1.392500 | 0.416667 |
| reference-geometric-scalar | 1.815500 | 0.166667 | 2.298333 | 0.333333 |
| AB+reference-geometric-scalar | 1.557167 | 0.333333 | 1.222667 | 0.833333 |
| reference-geometric-pairwise | 1.828833 | 0.166667 | 1.287333 | 0.500000 |
| AB+reference-geometric-pairwise | 1.557167 | 0.333333 | 1.128833 | 0.916667 |
| reference-bottleneck-probability | 1.828833 | 0.166667 | 1.287333 | 0.500000 |
| AB+reference-bottleneck-probability | 1.557167 | 0.333333 | 1.128833 | 0.916667 |
| reference-additive-trajectory | 1.798167 | 0.166667 | 1.575833 | 0.750000 |
| AB+reference-additive-trajectory | 1.557167 | 0.333333 | 0.943500 | 0.916667 |
| reference-combined | 1.900333 | 0.250000 | 1.938000 | 0.500000 |
| AB+reference-combined | 1.557167 | 0.333333 | 0.896000 | 0.833333 |
| learned-AB-utility | 2.135333 | 0.750000 | 1.910000 | 0.833333 |
| learned-AB-joint | 2.135333 | 0.750000 | 1.910000 | 0.833333 |
| learned-math-utility | 1.743667 | 0.583333 | 1.577833 | 0.416667 |
| shuffled-learned-math-utility | 1.436000 | 0.750000 | 1.777333 | 0.833333 |
| learned-math-joint | 1.743667 | 0.583333 | 1.577833 | 0.416667 |
| shuffled-learned-math-joint | 1.383833 | 0.666667 | 1.873333 | 0.833333 |
| learned-math+utility-utility | 0.063167 | 0.666667 | 0.279833 | 0.750000 |
| shuffled-learned-math+utility-utility | 1.840500 | 0.666667 | 1.697333 | 0.833333 |
| learned-math+utility-joint | 0.212333 | 0.583333 | 0.337833 | 0.750000 |
| shuffled-learned-math+utility-joint | 1.909000 | 0.583333 | 1.715167 | 0.750000 |
| learned-AB+math-utility | 1.596833 | 0.500000 | 1.802000 | 0.500000 |
| shuffled-learned-AB+math-utility | 1.930500 | 0.666667 | 2.263333 | 0.833333 |
| learned-AB+math-joint | 1.596833 | 0.500000 | 1.737833 | 0.416667 |
| shuffled-learned-AB+math-joint | 2.044000 | 0.750000 | 2.299333 | 0.833333 |
| learned-AB+math+utility-utility | 0.268167 | 0.500000 | 0.313167 | 0.750000 |
| shuffled-learned-AB+math+utility-utility | 1.955833 | 0.666667 | 1.890667 | 0.833333 |
| learned-AB+math+utility-joint | 0.345000 | 0.583333 | 0.328500 | 0.750000 |
| shuffled-learned-AB+math+utility-joint | 1.787833 | 0.666667 | 1.944000 | 0.833333 |

## B3D1 — matchedBySeed

| Architecture | Seed 11 utility regret | Seed 11 population regret | Seed 12 utility regret | Seed 12 population regret |
| --- | ---: | ---: | ---: | ---: |
| AB | 1.876000 | 2.500000 | 2.413000 | 1.000000 |
| archived-B3C-fixed-population | 2.389000 | 1.000000 | 0.899000 | 0.000000 |
| archived-B3C-multidomain-utility | 0.108000 | 2.500000 | 0.040000 | 0.500000 |
| archived-B3C-multidomain-joint | 0.502000 | 1.500000 | 0.040000 | 0.500000 |
| archived-B3C-original-math-geometric | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| archived-B3C-original-math-bottleneck | 1.472000 | 2.500000 | 1.844000 | 0.500000 |
| math-utility | 0.228000 | 2.500000 | 0.040000 | 0.500000 |
| AB+math-utility | 1.876000 | 2.500000 | 1.009000 | 1.000000 |
| privileged-utility | 0.000000 | 2.500000 | 0.000000 | 0.500000 |
| math-additive | 1.367000 | 2.000000 | 0.696000 | 0.500000 |
| AB+math-additive | 2.088000 | 2.500000 | 1.009000 | 1.000000 |
| privileged-additive | 0.672000 | 2.500000 | 0.696000 | 0.500000 |
| math-geometric | 2.915000 | 0.000000 | 2.164000 | 0.500000 |
| AB+math-geometric | 2.429000 | 1.000000 | 1.009000 | 1.000000 |
| privileged-geometric | 2.883000 | 0.000000 | 2.164000 | 0.500000 |
| math-bottleneck | 2.915000 | 0.000000 | 2.164000 | 0.500000 |
| AB+math-bottleneck | 2.429000 | 1.000000 | 0.800000 | 0.500000 |
| privileged-bottleneck | 2.883000 | 0.000000 | 2.164000 | 0.500000 |
| math-trajectory | 1.850000 | 1.500000 | 2.164000 | 0.500000 |
| AB+math-trajectory | 2.429000 | 1.000000 | 1.009000 | 1.000000 |
| privileged-trajectory | 1.126000 | 1.500000 | 2.164000 | 0.500000 |
| math-minimax | 1.367000 | 2.000000 | 1.656000 | 0.500000 |
| AB+math-minimax | 2.088000 | 2.500000 | 1.009000 | 1.000000 |
| privileged-minimax | 0.672000 | 2.500000 | 0.696000 | 0.500000 |
| reference-geometric-scalar | 2.915000 | 0.000000 | 2.164000 | 0.500000 |
| AB+reference-geometric-scalar | 2.429000 | 1.000000 | 1.009000 | 1.000000 |
| reference-geometric-pairwise | 1.853000 | 1.000000 | 0.872000 | 0.500000 |
| AB+reference-geometric-pairwise | 2.429000 | 1.000000 | 2.093000 | 1.000000 |
| reference-bottleneck-probability | 1.853000 | 1.000000 | 0.872000 | 0.500000 |
| AB+reference-bottleneck-probability | 2.429000 | 1.000000 | 2.093000 | 1.000000 |
| reference-additive-trajectory | 1.853000 | 1.000000 | 0.493000 | 1.000000 |
| AB+reference-additive-trajectory | 2.429000 | 1.000000 | 2.093000 | 1.000000 |
| reference-combined | 1.850000 | 1.500000 | 1.789000 | 1.000000 |
| AB+reference-combined | 2.429000 | 1.000000 | 0.800000 | 0.500000 |
| learned-AB-utility | 1.876000 | 2.500000 | 1.604000 | 0.500000 |
| learned-AB-joint | 1.876000 | 2.500000 | 1.604000 | 0.500000 |
| learned-math-utility | 1.364000 | 2.500000 | 2.164000 | 0.500000 |
| shuffled-learned-math-utility | 1.472000 | 2.500000 | 1.404000 | 0.500000 |
| learned-math-joint | 1.364000 | 2.500000 | 0.493000 | 1.000000 |
| shuffled-learned-math-joint | 1.472000 | 2.500000 | 1.404000 | 0.500000 |
| learned-math+utility-utility | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-math+utility-utility | 0.840000 | 2.500000 | 1.404000 | 0.500000 |
| learned-math+utility-joint | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-math+utility-joint | 0.840000 | 2.500000 | 1.404000 | 0.500000 |
| learned-AB+math-utility | 1.364000 | 2.500000 | 1.456000 | 0.500000 |
| shuffled-learned-AB+math-utility | 1.916000 | 2.500000 | 3.396000 | 0.500000 |
| learned-AB+math-joint | 1.364000 | 2.500000 | 1.456000 | 0.500000 |
| shuffled-learned-AB+math-joint | 1.916000 | 2.500000 | 3.396000 | 0.500000 |
| learned-AB+math+utility-utility | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-AB+math+utility-utility | 1.992000 | 2.500000 | 3.316000 | 0.500000 |
| learned-AB+math+utility-joint | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| shuffled-learned-AB+math+utility-joint | 1.992000 | 2.500000 | 3.396000 | 0.500000 |
| learned-neural-utility | 2.732000 | 2.500000 | 2.910000 | 1.500000 |
| shuffled-learned-neural-utility | 1.887000 | 2.000000 | 2.700000 | 0.500000 |
| learned-neural-joint | 2.076000 | 2.500000 | 2.910000 | 1.500000 |
| shuffled-learned-neural-joint | 1.887000 | 2.000000 | 2.700000 | 0.500000 |
| learned-math+neural-utility | 1.853000 | 1.000000 | 0.908000 | 0.500000 |
| shuffled-learned-math+neural-utility | 1.996000 | 2.500000 | 1.844000 | 0.500000 |
| learned-math+neural-joint | 1.853000 | 1.000000 | 0.809000 | 1.000000 |
| shuffled-learned-math+neural-joint | 1.996000 | 2.500000 | 1.844000 | 0.500000 |
| learned-AB+math+neural-utility | 1.367000 | 2.000000 | 0.880000 | 0.500000 |
| shuffled-learned-AB+math+neural-utility | 1.876000 | 2.500000 | 2.780000 | 0.500000 |
| learned-AB+math+neural-joint | 1.367000 | 2.000000 | 1.456000 | 0.500000 |
| shuffled-learned-AB+math+neural-joint | 1.876000 | 2.500000 | 2.780000 | 0.500000 |
| learned-full-utility | 1.197000 | 1.000000 | 0.040000 | 0.500000 |
| shuffled-learned-full-utility | 2.492000 | 2.500000 | 2.780000 | 0.500000 |
| neural-shuffled-learned-full-utility | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| learned-full-joint | 1.197000 | 1.000000 | 0.800000 | 0.500000 |
| shuffled-learned-full-joint | 2.492000 | 2.500000 | 2.780000 | 0.500000 |
| neural-shuffled-learned-full-joint | 0.000000 | 2.500000 | 0.040000 | 0.500000 |
| neural-LoRA-combined | 0.860000 | 2.500000 | 2.380000 | 0.500000 |
| AB+neural-LoRA-combined | 3.005000 | 1.000000 | 1.080000 | 0.500000 |
| neural-geometric-scalar | 1.158000 | 1.500000 | 2.103000 | 0.000000 |
| AB+neural-geometric-scalar | 2.568000 | 2.500000 | 0.899000 | 0.000000 |
| neural-geometric-pairwise | 1.392000 | 2.500000 | 4.532000 | 0.500000 |
| AB+neural-geometric-pairwise | 2.556000 | 2.500000 | 3.876000 | 0.500000 |
| neural-bottleneck-probability | 2.324000 | 2.500000 | 3.229000 | 1.000000 |
| AB+neural-bottleneck-probability | 2.260000 | 2.500000 | 2.413000 | 1.000000 |
| neural-additive-trajectory | 3.452000 | 2.500000 | 0.936000 | 0.500000 |
| AB+neural-additive-trajectory | 3.452000 | 2.500000 | 2.512000 | 0.500000 |
| neural-Wide-blend | 3.332000 | 2.500000 | 1.717000 | 1.000000 |
| neural-complementary | 2.076000 | 2.500000 | 0.997000 | 1.000000 |
| AB+neural-Wide-blend | 2.088000 | 2.500000 | 2.857000 | 1.000000 |
| AB+neural-complementary | 3.005000 | 1.000000 | 2.857000 | 1.000000 |
| math+neural-utility | 1.210000 | 1.500000 | 1.148000 | 0.500000 |
| AB+math+neural-utility | 1.524000 | 2.500000 | 0.960000 | 0.500000 |
| math+neural-additive | 1.853000 | 1.000000 | 0.997000 | 1.000000 |
| AB+math+neural-additive | 2.088000 | 2.500000 | 1.453000 | 1.000000 |
| math+neural-geometric | 2.915000 | 0.000000 | 1.717000 | 1.000000 |
| AB+math+neural-geometric | 2.429000 | 1.000000 | 1.244000 | 0.500000 |
| math+neural-bottleneck | 2.915000 | 0.000000 | 0.997000 | 1.000000 |
| AB+math+neural-bottleneck | 2.429000 | 1.000000 | 1.244000 | 0.500000 |
| math+neural-trajectory | 2.915000 | 0.000000 | 0.997000 | 1.000000 |
| AB+math+neural-trajectory | 2.429000 | 1.000000 | 1.453000 | 1.000000 |
| math+neural-minimax | 1.853000 | 1.000000 | 0.209000 | 1.000000 |
| AB+math+neural-minimax | 2.088000 | 2.500000 | 1.453000 | 1.000000 |

## B3D1 — representation summary

| Probe | Readout | Informative positions | Mean pair accuracy | Mean domain regret |
| --- | --- | ---: | ---: | ---: |
| geometric-scalar | math | 4 | 0.923516 | 0.875000 |
| geometric-scalar | Wide | 4 | 0.621264 | 44.437500 |
| geometric-scalar | AB | 4 | 0.497852 | 88.625000 |
| geometric-scalar | WideVsIdenticalForecast | 4 | 0.655318 | 49.750000 |
| geometric-pairwise | math | 4 | 0.920399 | 0.062500 |
| geometric-pairwise | Wide | 4 | 0.497498 | 0.312500 |
| geometric-pairwise | AB | 4 | 0.461268 | 0.531250 |
| geometric-pairwise | WideVsIdenticalForecast | 4 | 0.543494 | 0.250000 |
| bottleneck-probability | math | 4 | 0.920022 | 0.062500 |
| bottleneck-probability | Wide | 4 | 0.456740 | 0.343750 |
| bottleneck-probability | AB | 4 | 0.491465 | 0.500000 |
| bottleneck-probability | WideVsIdenticalForecast | 4 | 0.435521 | 0.234375 |
| additive-trajectory | math | 4 | 0.914765 | 0.031250 |
| additive-trajectory | Wide | 4 | 0.500384 | 0.781250 |
| additive-trajectory | AB | 4 | 0.483387 | 0.531250 |
| additive-trajectory | WideVsIdenticalForecast | 4 | 0.489795 | 0.656250 |

## B3D1 — per-position readout accuracy

| Position | Probe | Readout | Informative pairs | Pair accuracy | Selected domain regret |
| --- | --- | --- | ---: | ---: | ---: |
| 62027011-AB-t03 | geometric-scalar | math | 1448 | 0.981354 | 0.000000 |
| 62027011-AB-t03 | geometric-scalar | Wide | 1448 | 0.658149 | 14.750000 |
| 62027011-AB-t03 | geometric-scalar | AB | 1448 | 0.390884 | 129.750000 |
| 62027011-AB-t03 | geometric-scalar | WideVsIdenticalForecast | 1451 | 0.663680 | 51.500000 |
| 62027011-AB-t03 | geometric-pairwise | math | 914 | 0.969912 | 0.000000 |
| 62027011-AB-t03 | geometric-pairwise | Wide | 914 | 0.432166 | 0.000000 |
| 62027011-AB-t03 | geometric-pairwise | AB | 914 | 0.293217 | 0.750000 |
| 62027011-AB-t03 | geometric-pairwise | WideVsIdenticalForecast | 1126 | 0.492895 | 0.000000 |
| 62027011-AB-t03 | bottleneck-probability | math | 1088 | 0.977022 | 0.000000 |
| 62027011-AB-t03 | bottleneck-probability | Wide | 1088 | 0.501838 | 0.500000 |
| 62027011-AB-t03 | bottleneck-probability | AB | 1088 | 0.398897 | 0.750000 |
| 62027011-AB-t03 | bottleneck-probability | WideVsIdenticalForecast | 1166 | 0.551458 | 0.250000 |
| 62027011-AB-t03 | additive-trajectory | math | 1158 | 0.984888 | 0.000000 |
| 62027011-AB-t03 | additive-trajectory | Wide | 1158 | 0.525043 | 0.875000 |
| 62027011-AB-t03 | additive-trajectory | AB | 1158 | 0.387306 | 0.625000 |
| 62027011-AB-t03 | additive-trajectory | WideVsIdenticalForecast | 1370 | 0.531387 | 0.687500 |
| 62027011-learned-forecast-t03 | geometric-scalar | math | 817 | 0.943084 | 3.500000 |
| 62027011-learned-forecast-t03 | geometric-scalar | Wide | 817 | 0.429009 | 3.500000 |
| 62027011-learned-forecast-t03 | geometric-scalar | AB | 817 | 0.517136 | 29.000000 |
| 62027011-learned-forecast-t03 | geometric-scalar | WideVsIdenticalForecast | 814 | 0.469287 | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | math | 811 | 0.948829 | 0.000000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | Wide | 811 | 0.440814 | 0.250000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | AB | 811 | 0.514797 | 0.625000 |
| 62027011-learned-forecast-t03 | geometric-pairwise | WideVsIdenticalForecast | 812 | 0.403941 | 0.250000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | math | 811 | 0.948829 | 0.000000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | Wide | 811 | 0.430949 | 0.250000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | AB | 811 | 0.514797 | 0.625000 |
| 62027011-learned-forecast-t03 | bottleneck-probability | WideVsIdenticalForecast | 812 | 0.394089 | 0.250000 |
| 62027011-learned-forecast-t03 | additive-trajectory | math | 805 | 0.948447 | 0.000000 |
| 62027011-learned-forecast-t03 | additive-trajectory | Wide | 805 | 0.339130 | 1.000000 |
| 62027011-learned-forecast-t03 | additive-trajectory | AB | 805 | 0.513665 | 0.625000 |
| 62027011-learned-forecast-t03 | additive-trajectory | WideVsIdenticalForecast | 808 | 0.327970 | 1.000000 |
| 62027012-AB-t03 | geometric-scalar | math | 1153 | 0.910668 | 0.000000 |
| 62027012-AB-t03 | geometric-scalar | Wide | 1153 | 0.732003 | 82.250000 |
| 62027012-AB-t03 | geometric-scalar | AB | 1153 | 0.516912 | 133.250000 |
| 62027012-AB-t03 | geometric-scalar | WideVsIdenticalForecast | 1123 | 0.709706 | 71.000000 |
| 62027012-AB-t03 | geometric-pairwise | math | 983 | 0.878433 | 0.000000 |
| 62027012-AB-t03 | geometric-pairwise | Wide | 983 | 0.598169 | 0.750000 |
| 62027012-AB-t03 | geometric-pairwise | AB | 983 | 0.489318 | 0.750000 |
| 62027012-AB-t03 | geometric-pairwise | WideVsIdenticalForecast | 912 | 0.708333 | 0.500000 |
| 62027012-AB-t03 | bottleneck-probability | math | 951 | 0.876446 | 0.000000 |
| 62027012-AB-t03 | bottleneck-probability | Wide | 951 | 0.318612 | 0.625000 |
| 62027012-AB-t03 | bottleneck-probability | AB | 951 | 0.496320 | 0.625000 |
| 62027012-AB-t03 | bottleneck-probability | WideVsIdenticalForecast | 971 | 0.369722 | 0.437500 |
| 62027012-AB-t03 | additive-trajectory | math | 996 | 0.860442 | 0.125000 |
| 62027012-AB-t03 | additive-trajectory | Wide | 996 | 0.441767 | 0.500000 |
| 62027012-AB-t03 | additive-trajectory | AB | 996 | 0.485944 | 0.625000 |
| 62027012-AB-t03 | additive-trajectory | WideVsIdenticalForecast | 994 | 0.399396 | 0.437500 |
| 62027012-learned-forecast-t03 | geometric-scalar | math | 865 | 0.858960 | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-scalar | Wide | 865 | 0.665896 | 77.250000 |
| 62027012-learned-forecast-t03 | geometric-scalar | AB | 865 | 0.566474 | 62.500000 |
| 62027012-learned-forecast-t03 | geometric-scalar | WideVsIdenticalForecast | 1084 | 0.778598 | 76.500000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | math | 796 | 0.884422 | 0.250000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | Wide | 796 | 0.518844 | 0.250000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | AB | 796 | 0.547739 | 0.000000 |
| 62027012-learned-forecast-t03 | geometric-pairwise | WideVsIdenticalForecast | 981 | 0.568807 | 0.250000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | math | 761 | 0.877792 | 0.250000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | Wide | 761 | 0.575558 | 0.000000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | AB | 761 | 0.555848 | 0.000000 |
| 62027012-learned-forecast-t03 | bottleneck-probability | WideVsIdenticalForecast | 977 | 0.426817 | 0.000000 |
| 62027012-learned-forecast-t03 | additive-trajectory | math | 772 | 0.865285 | 0.000000 |
| 62027012-learned-forecast-t03 | additive-trajectory | Wide | 772 | 0.695596 | 0.750000 |
| 62027012-learned-forecast-t03 | additive-trajectory | AB | 772 | 0.546632 | 0.250000 |
| 62027012-learned-forecast-t03 | additive-trajectory | WideVsIdenticalForecast | 938 | 0.700426 | 0.500000 |

## B3D1 — discrimination gate (all 24 positions)

Each cell is old → repaired informative pair fraction; pass requires at least 0.10 and non-reference variation. Terminal any-zero is measured over candidate/hypothesis terminal evaluations.

| Position | Candidates | Terminal any-zero | Geometric scalar | Geometric pairwise | Bottleneck probability | Additive trajectory | Repaired all-pass |
| --- | ---: | ---: | --- | --- | --- | --- | --- |
| 62027011-AB-t01 | 60 | 0.0500 | 0.6305 → 0.7859 | 0.5644 → 0.6751 | 0.5158 → 0.6751 | 0.6266 → 0.6266 | True |
| 62027011-AB-t02 | 58 | 1.0000 | 0.0000 → 0.7834 | 0.0000 → 0.3866 | 0.0000 → 0.3866 | 0.5106 → 0.5106 | True |
| 62027011-AB-t03 | 57 | 1.0000 | 0.0000 → 0.9091 | 0.0000 → 0.7055 | 0.0000 → 0.7306 | 0.8584 → 0.8584 | True |
| 62027011-AB-t04 | 47 | 1.0000 | 0.0000 → 0.5375 | 0.0000 → 0.3117 | 0.0000 → 0.3108 | 0.3117 → 0.3117 | True |
| 62027011-AB-t05 | 39 | 1.0000 | 0.0000 → 0.4723 | 0.0000 → 0.4723 | 0.0000 → 0.4723 | 0.3212 → 0.3212 | True |
| 62027011-AB-t06 | 33 | 1.0000 | 0.0000 → 0.2822 | 0.0000 → 0.2822 | 0.0000 → 0.2822 | 0.2822 → 0.2822 | True |
| 62027011-learned-forecast-t01 | 60 | 0.0500 | 0.6085 → 0.7712 | 0.5486 → 0.6864 | 0.4949 → 0.6864 | 0.6311 → 0.6311 | True |
| 62027011-learned-forecast-t02 | 58 | 0.9828 | 0.0345 → 0.7834 | 0.0345 → 0.6981 | 0.0345 → 0.7018 | 0.6842 → 0.6842 | True |
| 62027011-learned-forecast-t03 | 54 | 1.0000 | 0.0000 → 0.5688 | 0.0000 → 0.5674 | 0.0000 → 0.5674 | 0.5646 → 0.5646 | True |
| 62027011-learned-forecast-t04 | 41 | 1.0000 | 0.0000 → 0.3146 | 0.0000 → 0.2732 | 0.0000 → 0.2305 | 0.3134 → 0.3134 | True |
| 62027011-learned-forecast-t05 | 35 | 1.0000 | 0.0000 → 0.1664 | 0.0000 → 0.1647 | 0.0000 → 0.1647 | 0.1647 → 0.1647 | True |
| 62027011-learned-forecast-t06 | 35 | 1.0000 | 0.0000 → 0.3916 | 0.0000 → 0.3916 | 0.0000 → 0.3916 | 0.3916 → 0.3916 | True |
| 62027012-AB-t01 | 61 | 0.0574 | 0.6251 → 0.6541 | 0.5377 → 0.5945 | 0.4705 → 0.5945 | 0.5945 → 0.5945 | True |
| 62027012-AB-t02 | 61 | 1.0000 | 0.0000 → 0.7164 | 0.0000 → 0.6295 | 0.0000 → 0.6295 | 0.6809 → 0.6809 | True |
| 62027012-AB-t03 | 54 | 1.0000 | 0.0000 → 0.7848 | 0.0000 → 0.6373 | 0.0000 → 0.6785 | 0.6946 → 0.6946 | True |
| 62027012-AB-t04 | 47 | 1.0000 | 0.0000 → 0.5347 | 0.0000 → 0.5310 | 0.0000 → 0.5310 | 0.5310 → 0.5310 | True |
| 62027012-AB-t05 | 39 | 1.0000 | 0.0000 → 0.5209 | 0.0000 → 0.5115 | 0.0000 → 0.5115 | 0.4022 → 0.4022 | True |
| 62027012-AB-t06 | 41 | 1.0000 | 0.0000 → 0.5622 | 0.0000 → 0.4780 | 0.0000 → 0.5122 | 0.5537 → 0.5537 | True |
| 62027012-learned-forecast-t01 | 59 | 0.7797 | 0.4629 → 0.7124 | 0.4021 → 0.6283 | 0.4372 → 0.6283 | 0.6283 → 0.6283 | True |
| 62027012-learned-forecast-t02 | 57 | 1.0000 | 0.0000 → 0.7675 | 0.0000 → 0.6504 | 0.0000 → 0.6523 | 0.7550 → 0.7550 | True |
| 62027012-learned-forecast-t03 | 56 | 1.0000 | 0.0000 → 0.7039 | 0.0000 → 0.6370 | 0.0000 → 0.6344 | 0.6091 → 0.6091 | True |
| 62027012-learned-forecast-t04 | 65 | 1.0000 | 0.0000 → 0.6615 | 0.0000 → 0.3327 | 0.0000 → 0.3322 | 0.3558 → 0.3558 | True |
| 62027012-learned-forecast-t05 | 59 | 1.0000 | 0.0000 → 0.8013 | 0.0000 → 0.7808 | 0.0000 → 0.7779 | 0.7832 → 0.7832 | True |
| 62027012-learned-forecast-t06 | 50 | 1.0000 | 0.0000 → 0.7290 | 0.0000 → 0.2269 | 0.0000 → 0.2269 | 0.2269 → 0.2269 | True |

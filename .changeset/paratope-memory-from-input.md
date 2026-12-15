---
'@platforma-open/milaboratories.paratope-clustering': minor
'@platforma-open/milaboratories.paratope-clustering.workflow': minor
'@platforma-open/milaboratories.paratope-clustering.software': patch
'@platforma-open/milaboratories.paratope-clustering.ui': patch
---

- Memory for paratope prediction and clustering is sized from the input, so large datasets no longer run out of memory and small ones request less
- Faster paratope prediction: it uses only the CPU cores granted to it
- The Memory setting, when set, is a minimum: a step still requests more when its input needs more

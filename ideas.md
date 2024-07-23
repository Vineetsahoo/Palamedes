# Future Ideas Backlog (PLAN.md §13)
# Ideas recorded here are either promoted cleanly as optional capabilities or intentionally deferred out of core scope.

- **SPEAR adaptive thresholding (Implemented as optional mode):** Added `threshold_mode="spear"` streaming quantile estimator in `palamedes/samm.py` (`ScoreDrift`) alongside default `"percentile"`, benchmarked in `evaluation/windows.py`.
- **HI-Large 97-day seasonal evaluation (Deferred — requires manual Kaggle download):** Replay IBM AMLworld HI-Large over 97 days to validate weekly payday & holiday seasonality patterns.
- **Argo CD GitOps sync (Deferred):** Point Argo CD at `palamedes-deploy` once deployment moves from local Kind to a multi-node cloud cluster.
- **OpenShift deployment overlay (Deferred):** Add an OpenShift Kustomize overlay with restricted SCC compatibility.

# Future Ideas Backlog (PLAN.md §13)
# Ideas implemented cleanly are noted below; environment-dependent items remain open for cluster/dataset execution.

- **SPEAR adaptive thresholding (Implemented as optional mode):** Added `threshold_mode="spear"` streaming quantile estimator in `palamedes/samm.py` (`ScoreDrift`) alongside default `"percentile"`, benchmarked in `evaluation/windows.py`.
- **Argo CD GitOps sync (Manifest ready):** Added `palamedes-deploy/argocd/application.yaml` targeting `palamedes-deploy/overlays/local` once deployment moves from local Kind runner to Argo CD.
- **OpenShift deployment overlay (Manifest & Kustomize verified):** Added `palamedes-deploy/overlays/openshift/kustomization.yaml` stripping hardcoded `runAsUser` and enforcing `RuntimeDefault` seccomp for restricted SCC compatibility.
- **HI-Large 97-day seasonal evaluation (Requires manual Kaggle download):** Replay IBM AMLworld HI-Large over 97 days to validate weekly payday & holiday seasonality patterns.

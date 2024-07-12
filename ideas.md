# Future Ideas Backlog (PLAN.md §13)
# Ideas recorded here are intentionally deferred out of the current milestone scope.

- **SPEAR adaptive thresholding:** Replace the rolling 95th-percentile history in `palamedes/samm.py` with SAMM's SPEAR streaming estimator and compare false alarm latency.
- **HI-Large 97-day seasonal evaluation:** Replay IBM AMLworld HI-Large over 97 days to validate weekly payday & holiday seasonality patterns.
- **Argo CD GitOps sync:** Point Argo CD at `palamedes-deploy` once deployment moves from local Kind to a multi-node cloud cluster.
- **OpenShift deployment overlay:** Add an OpenShift Kustomize overlay with restricted SCC compatibility.

# Setup script for private palamedes-deploy Kind cluster and self-hosted runner (Task 7.3)
# Run ONLY against the PRIVATE palamedes-deploy repository — never the public palamedes repo.

$ErrorActionPreference = "Stop"

Write-Host "1. Checking required tools (docker, kind, kubectl)..."
foreach ($tool in @("docker", "kind", "kubectl")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Write-Error "$tool is required on PATH. Install Docker Desktop + kind + kubectl first."
    }
}

$clusterExists = (kind get clusters) -contains "palamedes-local"
if (-not $clusterExists) {
    Write-Host "2. Creating local Kind cluster 'palamedes-local'..."
    kind create cluster --config "$PSScriptRoot\..\overlays\local\kind-config.yaml"
} else {
    Write-Host "2. Kind cluster 'palamedes-local' already exists."
}

Write-Host "3. Validating Kustomize manifests..."
kubectl apply -k "$PSScriptRoot\..\overlays\local"

Write-Host @"
4. Next manual step for Task 7.3 (GitHub Self-Hosted Runner):
   - Create a PRIVATE repository named 'palamedes-deploy' on GitHub.
   - Push only the contents of palamedes-deploy/ to that private repository.
   - Go to Settings -> Actions -> Runners -> New self-hosted runner on 'palamedes-deploy'.
   - NEVER register this runner on the public 'palamedes' repository.
"@

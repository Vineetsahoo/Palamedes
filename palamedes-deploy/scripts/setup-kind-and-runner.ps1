# Setup script for private Palamedes-deploy Kind cluster, Chaos Mesh (19.1), and runner (7.3).
# Run ONLY against the PRIVATE Palamedes-deploy repository — never the public Palamedes repo.

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path "$PSScriptRoot\..\.."

Write-Host "1. Ensuring local .env exists from .env.example (git-ignored)..."
if (-not (Test-Path "$RepoRoot\.env") -and (Test-Path "$RepoRoot\.env.example")) {
    Copy-Item "$RepoRoot\.env.example" "$RepoRoot\.env"
    Write-Host "   Created .env; fill JSM_API_KEY, DEPLOY_TOKEN, FIXBOT_APP_KEY locally before live integration."
}

Write-Host "2. Checking required tools (docker, kind, kubectl)..."
foreach ($tool in @("docker", "kind", "kubectl")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Write-Error "$tool is required on PATH. Install Docker Desktop + kind + kubectl first."
    }
}

$clusterExists = (kind get clusters) -contains "palamedes-local"
if (-not $clusterExists) {
    Write-Host "3. Creating local Kind cluster 'palamedes-local'..."
    kind create cluster --config "$PSScriptRoot\..\overlays\local\kind-config.yaml"
} else {
    Write-Host "3. Kind cluster 'palamedes-local' already exists."
}

Write-Host "4. Applying Palamedes base/local Kustomize manifests..."
kubectl apply -k "$PSScriptRoot\..\overlays\local"

Write-Host "5. Preparing Chaos Mesh namespace (Task 19.1)..."
kubectl create namespace chaos-mesh --dry-run=client -o yaml | kubectl apply -f -
Write-Host "   Install Chaos Mesh with: helm repo add chaos-mesh https://charts.chaos-mesh.org; helm install chaos-mesh chaos-mesh/chaos-mesh -n chaos-mesh --version 2.7.0"
Write-Host "   Then run: python palamedes-deploy/chaos/run_chaos.py start"

Write-Host @"
6. Final external account steps (7.3, 10.2, 17.2):
   - Create PRIVATE repo 'Vineetsahoo/Palamedes-deploy' pushing only palamedes-deploy/.
   - Register a self-hosted runner ONLY on 'Vineetsahoo/Palamedes-deploy' (Settings -> Actions -> Runners).
   - Add Jira Service Management key (JSM_API_KEY) and GitHub App key (FIXBOT_APP_KEY) per docs/setup-*.md.
"@

param(
    [string]$GitHubUser = "SchemedCoder",
    [string]$RepoName = "NIFTY-50-Automated-Dashboard-for-Breakout-of-Open-Interest",
    [switch]$Private
)

$ErrorActionPreference = "Stop"
$RepoUrl = "https://github.com/$GitHubUser/$RepoName.git"

Write-Host "Target GitHub Repository: $RepoUrl" -ForegroundColor Cyan

# Ensure origin points to NIFTY-50
$existingOrigin = git remote get-url origin 2>$null
if ($LASTEXITCODE -eq 0 -and $existingOrigin) {
    if ($existingOrigin -ne $RepoUrl) {
        git remote set-url origin $RepoUrl
        Write-Host "Updated remote 'origin' -> $RepoUrl" -ForegroundColor Yellow
    }
} else {
    git remote add origin $RepoUrl
    Write-Host "Added remote 'origin' -> $RepoUrl" -ForegroundColor Green
}

# If GITHUB_TOKEN is provided, create the repo automatically if it does not exist
if ($env:GITHUB_TOKEN) {
    $headers = @{
        Authorization = "Bearer $($env:GITHUB_TOKEN)"
        Accept        = "application/vnd.github+json"
    }
    try {
        Invoke-RestMethod -Uri "https://api.github.com/repos/$GitHubUser/$RepoName" -Headers $headers -Method Get | Out-Null
        Write-Host "Repository $GitHubUser/$RepoName already exists on GitHub." -ForegroundColor Green
    } catch {
        Write-Host "Creating repository $GitHubUser/$RepoName via GitHub API..." -ForegroundColor Yellow
        $body = @{
            name        = $RepoName
            description = "NIFTY 50 Live Change in Open Interest, Difference Breakout & 5-Rule Options Dashboard"
            private     = [bool]$Private
        } | ConvertTo-Json
        Invoke-RestMethod -Uri "https://api.github.com/user/repos" -Headers $headers -Method Post -Body $body -ContentType "application/json" | Out-Null
        Write-Host "Created $GitHubUser/$RepoName!" -ForegroundColor Green
    }
} elseif (Get-Command gh -ErrorAction SilentlyContinue) {
    $visibility = if ($Private) { "--private" } else { "--public" }
    gh repo view "$GitHubUser/$RepoName" 2>$null
    if ($LASTEXITCODE -ne 0) {
        gh repo create "$GitHubUser/$RepoName" $visibility --source=. --remote=origin --push
        exit $LASTEXITCODE
    }
}

Write-Host "Pushing branch 'main' to origin..." -ForegroundColor Cyan
git push -u origin main

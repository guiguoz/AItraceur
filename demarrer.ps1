# demarrer.ps1 — Lance les trois services AItraceur dans des fenetres separees
# Usage : .\demarrer.ps1

$root = $PSScriptRoot

Start-Process powershell -ArgumentList "-NoExit", "-Command", `
    "cd '$root\backend\tile-service'; Write-Host '[Tile Service] demarrage...' -ForegroundColor Cyan; node server.js"

Start-Process powershell -ArgumentList "-NoExit", "-Command", `
    "cd '$root\backend'; Write-Host '[Backend] demarrage...' -ForegroundColor Green; uvicorn src.main:app --reload"

Start-Process powershell -ArgumentList "-NoExit", "-Command", `
    "cd '$root\frontend'; Write-Host '[Frontend] demarrage...' -ForegroundColor Yellow; npm run dev"

Write-Host "Trois fenetres lancees." -ForegroundColor White
Write-Host "  Tile service : http://localhost:8089"
Write-Host "  Backend      : http://localhost:8000"
Write-Host "  Frontend     : http://localhost:5173"

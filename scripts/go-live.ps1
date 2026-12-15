# Puts Petrichor on Lichess. The owner runs this: it asks for the bot token,
# keeps it only in this window's memory, and never writes it to disk.
#
#   go-live.ps1               answer challenges and challenge other bots to rated 3+2 games
#   go-live.ps1 -Casual       the same, but its own challenges are casual (use this for a first test)
#   go-live.ps1 -Seek 60+1    challenge at another clock (seconds+increment)
#   go-live.ps1 -AnswerOnly   only answer challenges, never send one
param(
    [string]$Seek = '180+2',
    [switch]$Casual,
    [switch]$AnswerOnly,
    [int]$DailyGames = 60
)
$ErrorActionPreference = 'Stop'

$secure = Read-Host 'Paste the Lichess token (it stays hidden) and press Enter' -AsSecureString
$token = [System.Net.NetworkCredential]::new('', $secure).Password
if (-not $token) { throw 'No token entered.' }
$headers = @{ Authorization = "Bearer $token" }

$me = Invoke-RestMethod -Uri 'https://lichess.org/api/account' -Headers $headers
Write-Host "Signed in as $($me.username)."

if ($me.title -ne 'BOT') {
    if ($me.count.all -gt 0) {
        throw "This account has already played $($me.count.all) games, so Lichess will not turn it into a bot. Use a fresh account."
    }
    $answer = Read-Host "Turn $($me.username) into a bot account? This cannot be undone. Type yes to continue"
    if ($answer -ne 'yes') {
        Write-Host 'Stopped. Nothing was changed.'
        return
    }
    Invoke-RestMethod -Method Post -Uri 'https://lichess.org/api/bot/account/upgrade' -Headers $headers | Out-Null
    Write-Host "$($me.username) is now a bot account."
}

$env:LICHESS_BOT_TOKEN = $token
Push-Location (Join-Path $PSScriptRoot '..')
try {
    Write-Host 'Starting Petrichor. Leave this window open; press Ctrl+C to stop.'
    $options = @('--owner-start-live')
    if (-not $AnswerOnly) {
        $options += @('--seek', $Seek, '--daily-games', $DailyGames)
        if ($Casual) { $options += '--casual' }
    }
    python -B scripts/bridge.py @options
} finally {
    Pop-Location
    Remove-Item Env:LICHESS_BOT_TOKEN -ErrorAction SilentlyContinue
}

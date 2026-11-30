# Creates synthetic speech for the opt-in real-Whisper smoke test (Windows).
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskArtifacts = Join-Path $taskRoot 'artifacts'
New-Item -ItemType Directory -Force -Path $taskArtifacts | Out-Null
Add-Type -AssemblyName System.Speech
$taskSynthesizer = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $taskDutchVoice = $taskSynthesizer.GetInstalledVoices() |
        Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'nl' } |
        Select-Object -First 1
    if (-not $taskDutchVoice) { throw 'Installeer eerst een Nederlandse Windows-spraakstem.' }
    $taskEnglishVoice = $taskSynthesizer.Voice.Name
    $taskSynthesizer.SelectVoice($taskDutchVoice.VoiceInfo.Name)
    $taskSynthesizer.SetOutputToWaveFile((Join-Path $taskArtifacts 'synthetisch-interview-nl.wav'))
    $taskSynthesizer.Speak('Dit is een synthetische testopname. De aarde draait om de zon. Op zeeniveau kookt water bij honderd graden Celsius. Ik vind wetenschap interessant. Journalisten kunnen de uitspraken controleren aan de hand van onafhankelijke publicaties.')
    $taskSynthesizer.SetOutputToNull()
    $taskSynthesizer.SelectVoice($taskEnglishVoice)
    $taskSynthesizer.SetOutputToWaveFile((Join-Path $taskArtifacts 'synthetic-interview.wav'))
    $taskSynthesizer.Speak('This is a synthetic test recording for Bronspoor. Water boils at one hundred degrees Celsius at standard atmospheric pressure. The Earth travels around the Sun once a year. Every claim should be checked against reliable sources.')
} finally {
    $taskSynthesizer.Dispose()
}

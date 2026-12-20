$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$rec = $null
try {
    $culture = [System.Globalization.CultureInfo]::GetCultureInfo('en-US')
    $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine($culture)
    $rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
    $rec.SetInputToDefaultAudioDevice()
    $rec.InitialSilenceTimeout = [TimeSpan]::FromSeconds(8)
    $rec.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.2)
    $rec.BabbleTimeout = [TimeSpan]::FromSeconds(12)
    [Console]::Out.WriteLine("VOICE_READY")
    [Console]::Out.Flush()
    $result = $rec.Recognize([TimeSpan]::FromSeconds(15))
    if ($result -and $result.Text -and $result.Text.Trim().Length -gt 0) {
        [Console]::Out.WriteLine("VOICE_TEXT:" + $result.Text.Trim())
    } else {
        [Console]::Out.WriteLine("VOICE_EMPTY")
    }
    [Console]::Out.Flush()
} catch {
    [Console]::Out.WriteLine("VOICE_ERROR:" + $_.Exception.Message)
    [Console]::Out.Flush()
    exit 1
} finally {
    if ($null -ne $rec) {
        $rec.Dispose()
    }
}

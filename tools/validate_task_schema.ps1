param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$results = Join-Path $root 'test-results'
$xmlPath = Join-Path $results 'cron-logon-validate-only.xml'
$python = Join-Path $root '.venv\Scripts\python.exe'
$generator = @"
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import fineops_schedule as schedule
user = os.environ['USERDOMAIN'] + '\\' + os.environ['USERNAME']
text = schedule.task_xml(r'C:\FineOps\FineOps.exe', r'--schedule-daemon --data-dir "C:\FineOpsData"', user, r'C:\FineOps', delay_min=2, catch_up=True)
Path(sys.argv[2]).write_text(text, encoding='utf-16')
"@
& $python -c $generator $root $xmlPath
if ($LASTEXITCODE) { throw 'Failed to generate the current scheduler XML.' }
[xml]$definition = Get-Content -LiteralPath $xmlPath -Raw -Encoding Unicode
$ns = [System.Xml.XmlNamespaceManager]::new($definition.NameTable)
$ns.AddNamespace('t', 'http://schemas.microsoft.com/windows/2004/02/mit/task')
if (!$definition.SelectSingleNode('//t:LogonTrigger', $ns)) { throw 'The current task definition lacks a logon trigger.' }
if ($definition.SelectSingleNode('//t:Triggers/t:TimeTrigger', $ns)) { throw 'Unexpected time trigger in login-only task definition.' }
if ($definition.SelectSingleNode('//t:Triggers/t:CalendarTrigger', $ns)) { throw 'Unexpected calendar trigger in login-only task definition.' }
$service = New-Object -ComObject 'Schedule.Service'
$service.Connect()
$folder = $service.GetFolder('\')
$userId = "$env:USERDOMAIN\$env:USERNAME"
$name = 'FineOps-Cron-ValidateOnly-' + [guid]::NewGuid().ToString('N')
$before = @($folder.GetTasks(0) | ForEach-Object { $_.Name })
if ($before -contains $name) { throw 'Validation-only task name unexpectedly exists.' }
# TASK_VALIDATE_ONLY = 0x1: Task Scheduler validates XML syntax without registering it.
$null = $folder.RegisterTask($name, $definition.OuterXml, 0x1, $userId, $null, 3, $null)
$after = @($folder.GetTasks(0) | ForEach-Object { $_.Name })
if ($after -contains $name) { throw 'TASK_VALIDATE_ONLY unexpectedly left a registered task.' }
$evidence = [ordered]@{
    success = $true
    mode = 'TASK_VALIDATE_ONLY (0x1), no registration or execution'
    definition = 'current-user LogonTrigger starts --schedule-daemon; precise schedule stored in APScheduler SQLite'
    validated_at = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTimeOffset]::UtcNow, 'China Standard Time').ToString('o')
    task_name = $name
    registered_after_validation = $false
}
$evidence | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $results 'peak-task-schema-validation-current.json') -Encoding utf8
$evidence | ConvertTo-Json -Depth 5

$src = @"
using System;
using System.Runtime.InteropServices;
public class Win {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
}
"@
Add-Type -TypeDefinition $src -ErrorAction SilentlyContinue
$p = Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -ne '' } | Select-Object -First 1
if ($p) {
  $h = $p.MainWindowHandle
  if ([Win]::IsIconic($h)) { [Win]::ShowWindow($h, 9) | Out-Null }
  [Win]::ShowWindow($h, 3) | Out-Null
  [Win]::SetForegroundWindow($h) | Out-Null
  Start-Sleep -Milliseconds 800
  Write-Output "activated: $($p.MainWindowTitle) handle=$h"
} else {
  Write-Output "no chrome main window"
}

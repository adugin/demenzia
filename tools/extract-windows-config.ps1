<#
.SYNOPSIS
    Read the AmneziaVPN Windows client's stored configuration, decrypting the
    server list, so it can be moved to a Linux install.

.DESCRIPTION
    The Windows client keeps its settings in the registry under
    HKCU\Software\AmneziaVPN.ORG\AmneziaVPN, not in a file.

      * Servers\serversList is encrypted with AES-256-CBC. The key and IV live
        in Windows Credential Manager as the generic credentials
        "settingsKeyTag" and "settingsIvTag" (32-byte key; the first 16 bytes of
        the stored IV are used).
      * Conf\ExceptSites and Conf\ForwardSites -- the split-tunnelling lists --
        are NOT encrypted. SecureQSettings encrypts only Servers/serversList.

    QSettings stores non-native types as REG_BINARY holding UTF-16LE text of the
    form "@ByteArray(<latin1 bytes>)" or "@Variant(<latin1 bytes>)"; this script
    undoes that wrapping.

    Everything here is read-only: the registry is never written and the
    credential store is only read, so a running client is not disturbed. Key
    material is never printed.

.PARAMETER OutputDir
    Where to write the extracted files. Created if missing.

.EXAMPLE
    .\extract-windows-config.ps1 -OutputDir C:\Temp\amnezia-export
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$OutputDir
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $OutputDir)) { New-Item -ItemType Directory -Path $OutputDir | Out-Null }

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class CredApi {
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
  public struct CREDENTIAL {
    public uint Flags; public uint Type; public IntPtr TargetName; public IntPtr Comment;
    public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
    public uint CredentialBlobSize; public IntPtr CredentialBlob;
    public uint Persist; public uint AttributeCount; public IntPtr Attributes;
    public IntPtr TargetAlias; public IntPtr UserName;
  }
  [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
  public static extern bool CredReadW(string target, uint type, uint flags, out IntPtr credential);
  [DllImport("advapi32.dll")]
  public static extern void CredFree(IntPtr buffer);
}
"@

function Get-CredentialBlob([string]$Target) {
    $ptr = [IntPtr]::Zero
    if (-not [CredApi]::CredReadW($Target, 1, 0, [ref]$ptr)) {
        throw "CredRead failed for '$Target' (win32 error $([Runtime.InteropServices.Marshal]::GetLastWin32Error())). Is the AmneziaVPN client installed for this user?"
    }
    try {
        $c = [Runtime.InteropServices.Marshal]::PtrToStructure($ptr, [Type][CredApi+CREDENTIAL])
        $bytes = New-Object byte[] $c.CredentialBlobSize
        [Runtime.InteropServices.Marshal]::Copy($c.CredentialBlob, $bytes, 0, $c.CredentialBlobSize)
        return $bytes
    } finally {
        [CredApi]::CredFree($ptr)
    }
}

function Expand-QSettingsValue([byte[]]$Raw, [string]$Prefix) {
    $text = [System.Text.Encoding]::Unicode.GetString($Raw).TrimEnd([char]0)
    if (-not $text.StartsWith($Prefix)) {
        throw "expected a value starting with '$Prefix'"
    }
    $inner = $text.Substring($Prefix.Length, $text.Length - $Prefix.Length - 1)  # drop the trailing ')'
    $bytes = New-Object byte[] $inner.Length
    for ($i = 0; $i -lt $inner.Length; $i++) {
        $code = [int][char]$inner[$i]
        if ($code -gt 255) { throw "unexpected non-latin1 code unit at offset $i" }
        $bytes[$i] = [byte]$code
    }
    return $bytes
}

$base = "HKCU:\Software\AmneziaVPN.ORG\AmneziaVPN"
if (-not (Test-Path $base)) { throw "no AmneziaVPN settings found at $base" }

Write-Output "reading credential store"
$key = Get-CredentialBlob "settingsKeyTag"
$iv  = Get-CredentialBlob "settingsIvTag"
Write-Output ("  key {0} bytes, iv {1} bytes" -f $key.Length, $iv.Length)

Write-Output "decrypting the server list"
$wrapped = Expand-QSettingsValue (Get-ItemProperty "$base\Servers").serversList "@ByteArray("
$magic = [System.Text.Encoding]::ASCII.GetBytes("EncData")
$hasMagic = $wrapped.Length -gt $magic.Length
for ($i = 0; $i -lt $magic.Length -and $hasMagic; $i++) {
    if ($wrapped[$i] -ne $magic[$i]) { $hasMagic = $false }
}

if ($hasMagic) {
    $cipher = New-Object byte[] ($wrapped.Length - $magic.Length)
    [Array]::Copy($wrapped, $magic.Length, $cipher, 0, $cipher.Length)
    $aes = [System.Security.Cryptography.Aes]::Create()
    $aes.Mode = [System.Security.Cryptography.CipherMode]::CBC
    $aes.Padding = [System.Security.Cryptography.PaddingMode]::PKCS7
    $aes.KeySize = 256
    $aes.Key = $key[0..31]
    $aes.IV  = $iv[0..15]
    $plain = $aes.CreateDecryptor().TransformFinalBlock($cipher, 0, $cipher.Length)
    $aes.Dispose()
    Write-Output ("  decrypted {0} bytes" -f $plain.Length)
} else {
    # Older clients, or a build with encryption disabled, store it in the clear.
    Write-Output "  value is not encrypted"
    $plain = $wrapped
}
[IO.File]::WriteAllBytes((Join-Path $OutputDir "serverslist.qvariant"), $plain)

Write-Output "reading split-tunnelling lists"
foreach ($name in @("ExceptSites", "ForwardSites")) {
    $value = (Get-ItemProperty "$base\Conf").$name
    if ($null -ne $value) {
        $bytes = Expand-QSettingsValue $value "@Variant("
        [IO.File]::WriteAllBytes((Join-Path $OutputDir "$name.qvariant"), $bytes)
        Write-Output ("  {0}: {1} bytes" -f $name, $bytes.Length)
    } else {
        Write-Output "  $name: not set"
    }
}

Write-Output "reading scalar settings"
$conf = Get-ItemProperty "$base\Conf"
$scalars = @{}
foreach ($k in @("routeMode", "appsRouteMode", "sitesSplitTunnelingEnabled",
                 "appsSplitTunnelingEnabled", "primaryDns", "secondaryDns",
                 "useAmneziaDns", "appLanguage", "autoConnect", "startMinimized")) {
    if ($null -ne $conf.$k) { $scalars[$k] = $conf.$k }
}
$scalars["defaultServerIndex"] = (Get-ItemProperty "$base\Servers").defaultServerIndex
$scalars | ConvertTo-Json | Out-File -FilePath (Join-Path $OutputDir "conf.json") -Encoding utf8

Write-Output ""
Write-Output "written to $OutputDir"
Write-Output "NOTE: these files contain your VPN private keys. Transfer them over a"
Write-Output "      trusted channel and delete them when the migration is done."

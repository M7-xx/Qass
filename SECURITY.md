# Security

## Reporting a vulnerability

Please don't open a public issue for a security problem. Report it privately on GitHub instead: on this repository, open **Security**, then **Report a vulnerability**. Only the maintainer sees it.

Tell us what you found, how to reproduce it, and which Qass version you used (in Qass: **Settings → About**). We reply as soon as we can and credit you in the release notes if you like.

## Supported versions

Only the latest release gets security fixes. Download it from [the releases page](https://github.com/M7-xx/Qass/releases). Your settings are kept.

## What Qass touches

- **Your videos:** Qass only reads the files you open and writes the files you export. It never changes the originals.
- **The network, in two cases only:**
  - **Update check** (GitHub version only, can be switched off in Settings): asks `api.github.com` for the newest release, at most twice a day. Nothing about you or your files is sent. Nothing is downloaded or installed by itself.
  - **Share to Streamable** (only when you click it): opens streamable.com in your browser and hands it the video you chose. You sign in on Streamable's own site; Qass never sees your password.
- **Files it writes:** `%APPDATA%\Qass\settings.json` (your settings), `%APPDATA%\Qass\error.log` (only if Qass crashes), and `%APPDATA%\Qass\browser-profile-*` (the Streamable sign-in for the browser window it opens). While you work it keeps temporary files in your Temp folder and deletes them when you close Qass.
- No telemetry, no analytics, no account. It runs as you, never as administrator.

## Getting Qass safely

- Download Qass only from [the releases page](https://github.com/M7-xx/Qass/releases) or the Microsoft Store.
- Every release is built in the open by GitHub Actions from the source in this repository, and lists the SHA-256 of the exe in `Qass.exe.sha256`. To check a download, run this in PowerShell and compare the result:

  ```powershell
  Get-FileHash .\Qass.exe
  ```

- The exe isn't code-signed, so Windows may warn about an unknown publisher. The SHA-256 check shows that your file is the one GitHub built. It does not prove who published it. The Microsoft Store version is signed by Microsoft.

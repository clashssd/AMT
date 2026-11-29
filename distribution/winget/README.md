# winget manifest (microsoft/winget-pkgs)

Файл: `packages/c/clashssd/AMT.Chat/1.1.48/clashssd.AMT.Chat.yaml` в
[microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs).

Открыть PR: форкнуть `microsoft/winget-pkgs` → создать каталоги `packages/c/clashssd/AMT.Chat/1.1.48/`
с этим манифестом → PR.

> Версия и URL подставляются под текущий релиз. После обновления версии —
> добавить новый каталог `1.1.x/` и обновить `versionHistory`.

```yaml
# yaml-language-server: $schema=https://raw.githubusercontent.com/microsoft/winget-cli/main/schemas/manifest.json
#
# Generated from https://aka.ms/winget-cli-json
#
# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.
PackageIdentifier: "clashssd.AMT.Chat"
PackageVersion: "1.1.48"
PackageLocale: "en-US"
Publisher: "clashssd"
PublisherUrl: "https://github.com/clashssd/AMT"
PublisherSupportUrl: "https://github.com/clashssd/AMT/issues"
Author: "clashssd"
PackageName: "AMT Chat"
ProductUrl: "https://clashssd.github.io/AMT/"
License: "Open Core (MIT) / Proprietary"
LicenseUrl: "https://github.com/clashssd/AMT/blob/main/LICENSE"
Description: "Local-first AI assistant for Windows: chat with any OpenAI-compatible or local model, agents & skills, MCP servers, offline voice, media generation, safe tool-calling. No cloud, no account, no telemetry."
Icons:
  - Url: "https://github.com/clashssd/AMT/raw/main/frontend/assets/icon-256.png"
    Thumbnail: "https://github.com/clashssd/AMT/raw/main/frontend/assets/icon-256.png"
    Size: 256
    Type: "image/png"
Installers:
  - Architecture: x64
    Url: "https://github.com/clashssd/AMT/releases/download/v1.1.48/AMT-Chat-1.1.48-win-x64-setup.exe"
    InstallerHash: "SHA256: <fill-from-SHA256SUMS.txt>"
    InstallerType: nsis
    Scope: user
    ProductName: "AMT Chat"
ManifestType: singleton
ManifestVersion: 1.9.0
```

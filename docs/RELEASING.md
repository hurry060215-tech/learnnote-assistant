# Releasing LearnNote

This checklist is for maintainers publishing a desktop, extension, container, or website release.

## Required checks

1. Update `APP_VERSION`, the extension manifest version, installer fallback version, cache-busting asset versions, and release links together.
2. Run:

   ```powershell
   .\scripts\audit-stage.ps1
   .\scripts\audit-product-acceptance.ps1 -Browser edge -RequireRealSiteAudits
   ```

3. Build the Windows installer and run the fresh-install and previous-version upgrade smoke tests.
   Before first launch, the release workflow compares every installed product file
   with the portable ZIP using SHA-256. The uninstaller creates its own files.
   Only the root user data folder is excluded from the installer. Nested runtime
   paths such as `_internal/cv2/data` must survive. Retained diagnostic installers
   have no sibling archive and cannot publish.
4. Confirm the extension package contains only reviewed runtime files and branded icons.
5. Confirm `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`, `PRIVACY.md`, `SECURITY.md`, and `SUPPORT.md` are present in the portable package.
6. Open a pull request. `main` requires the `checks` status and resolved review conversations.
7. After merge, create an annotated `vX.Y.Z` tag. The Desktop Release workflow publishes the installer, portable ZIP, extension ZIP, and checksums.

Installed acceptance capabilities are defined in `scripts/installed-acceptance-policy.json`.
Fresh releases from 0.2.17 onward must run the retained reading/paging fixtures and
the source-bound architecture checks; increasing the version must not remove these
gates. Historical diagnostic releases retain their reviewed predecessor pins.
New versions select the highest published stable version below the candidate as
their upgrade baseline, with installer identity and SHA-256 verification retained.

The desktop Update Center downloads complete official assets in the background.
Applying an installed-client update is deferred until active tasks are gone;
the updater snapshots only application files, runs `LearnNote.exe --health-check`
after Inno Setup exits, and restores the snapshot on installer or health-check
failure. Portable and source-development directories are never overwritten by
the bridge.

## Windows media, PDF and release contents

Build the media SDK from the six pinned archives with the [cross-build
instructions](../scripts/media-runtime/README.md). Only the packaging
environment rebinds PyAV. The normal test environment stays separate, including
fixture tools. The release workflow ships the same seven FFmpeg DLLs for the
CLI, ASR and OCR, the original source archives and license files, and a copy of
the build instructions. Verify real HLS and DASH segment reads before release.

After PyInstaller, stage the runtime with
`python scripts/media-runtime/windows_media.py stage`. Unpack only the approved
extension ZIP to `dist/LearnNote/extension`. The following checks run on that tree.

```powershell
python scripts/prepare-release-docs.py dist/LearnNote --installer-include build/learnnote-retired.iss
python scripts/media-runtime/windows_media.py audit
python scripts/audit-release-tree.py dist/LearnNote --output build/release-tree-audit.json
python scripts/test-installed-pdf.py --executable dist/LearnNote/LearnNote.exe
python scripts/build-provenance.py --staged dist/LearnNote
```

Use the packaging interpreter for the SBOM. Its Python entries describe the
build environment, and separate files identify the media binaries and matching
archives. Verify the shipped README, help, source checksums and PDFium notices.
The installer retirement list is limited to exact digests of older files absent
from the new installation. Compare every previous portable ZIP with the incoming
tree, including versioned Python metadata. Verify both the published ZIP hash
and the packaged executable hash before recording any old file digest. A
version can have several valid RECORD files from different builds.

A 0.2.23–0.2.25 installation upgraded to 0.2.26 can retain 36 old metadata files,
one runtime DLL and empty directories. Starting with the next installer build,
include those known files and recognize 0.2.26 for later upgrades. Remove only
empty directories derived from the verified list, deepest first. Preserve
directories still in the incoming package, links, changed files and unknown
contents. Never recursively delete an install tree. The updater must leave the
user's data and connection settings alone.

## Windows signing

发布前还应执行 `python scripts/check-workflow-shells.py` 和 UI visual acceptance。
`scripts/publish-release.ps1` 会复用未公开的 draft，补齐资产，下载后与 `SHA256SUMS.txt` 逐项比较，再公开。
可先使用 `-ValidateOnly` 验证本地资产；此模式不调用 GitHub。已公开版本只允许验证，不允许用重跑覆盖二进制。

发布前还必须核对远端完整资产清单与本地审核清单一致，包括文件名、大小和校验和。
空文件、意外文件、缺失文件、大小/摘要不符或中途状态改变都会阻止公开。
若 draft 存在意外文件，先人工检查并决定保留或移除；脚本不会自动删除这些文件，也不会把它们一并公开。
上传或下载复核失败后可以重跑同一 tag：复用原 draft、补齐资产、重新核验，再公开一次。
已经 published 的 tag 重跑只有读取/下载核验，不上传、不替换、不重新发布。

每次构建额外输出 `LearnNote-SBOM.json`、`LearnNote-Resolved-Requirements.txt` 和 `LearnNote-Build-Source.json`。
Windows x64/Python 3.12 构建使用 `backend/requirements.windows-py312.lock.txt` 的固定版本（含桌面、OCR和构建工具）。这些文件描述实际构建环境与源码，不等同于逐字节可复现的二进制承诺。tag 工作流会生成 GitHub provenance attestation；需要仓库支持对应 Actions 权限。
建议将相关 PR 的 UI visual acceptance 也配置为仓库 required check；工作流文件本身不会自动更改分支保护规则。

The release workflow supports Authenticode signing for both `LearnNote.exe` and the installer. Configure these repository Actions secrets:

- `WINDOWS_SIGNING_CERT_BASE64`: base64-encoded PFX certificate;
- `WINDOWS_SIGNING_CERT_PASSWORD`: PFX password;
- `WINDOWS_SIGNING_TIMESTAMP_URL`: RFC 3161 timestamp URL, optional.

Without the certificate, builds remain checksum-verified but Windows can display an unknown-publisher warning. The current dependency ranges and hosted build tools do not provide bit-for-bit reproducible binaries.

## macOS signing

For the optional macOS preview workflow, see the separate
[macOS signing and notarization setup guide](MACOS_SIGNING.md). It documents
owner-controlled credentials, final-archive verification, and the remaining
distribution checks. Configuration and a source-level workflow correction do
not establish signed-distribution acceptance.

## Browser stores

The Windows release workflow pins Inno Setup 7.1.0 and checks the resolved ISCC
path before compiling. Verify the compiler version against the official Inno
Setup download page before changing the pinned build tool.

Store publishing requires maintainer-owned Chrome Web Store and Microsoft Edge Add-ons accounts. The reviewed listing copy and permission rationale live in:

- `extension/STORE_LISTING.md`
- `extension/PERMISSION_JUSTIFICATION.md`
- `PRIVACY.md`
- `site/privacy.html`

Upload the versioned extension ZIP produced by the release workflow. Do not upload a source-tree ZIP containing tests, task artifacts, or local configuration.

After approval, add store IDs and official listing URLs to the website and README. Store-installed extensions update through the browser; unpacked development extensions still require the user to click **Reload** after a client update.

## Docker and website

- The container workflow publishes `latest` and commit-SHA images from `main`, plus an immutable semantic-version image for each `vX.Y.Z` tag.
- GitHub Pages deploys only after desktop/mobile visual acceptance.
- A remote Docker deployment changes the local-only security boundary. Follow `SECURITY.md` and require HTTPS and authentication.

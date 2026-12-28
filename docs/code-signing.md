# Code signing policy

**Status:** Windows releases are not signed yet. This page describes how signing works once SignPath Foundation accepts the project.

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

## What is signed

`eye.exe`, `eye-full.exe` and `Eye-Desktop.exe` from the [release page](https://github.com/felixpauls487-del/eye/releases/latest). GitHub Actions builds them from the source in this repository. The libraries packaged with them, such as Qt, come from their own projects and are not signed by eye.

To check a file, open its properties in Windows and select **Digital Signatures**, or run `Get-AuthenticodeSignature .\eye.exe` in PowerShell. Every release also has a `SHA256SUMS` file.

## Team roles

- Committers and reviewers: [felixpauls487-del](https://github.com/felixpauls487-del), [tritongg](https://github.com/tritongg)
- Approver: [felixpauls487-del](https://github.com/felixpauls487-del)

Every change comes through a pull request. The approver confirms each release by hand before it is signed. All members use two-factor authentication on GitHub and SignPath.

## Privacy policy

eye has no telemetry and no account. It connects to other systems only for these actions:

- **Search** sends your query to the selected search providers. Keenable receives it only after you have turned it on. It keeps the query and your IP address and may use them to train its products.
- **Opening a link** contacts that site and the sites it redirects to.
- **Asking a model** sends your question and the selected text to the address you set up. The desktop shows a preview first. In the terminal, `--ask` sends it directly.
- **Rendering a page** with `--render` opens it in a hidden browser, which also loads scripts and styles from the same site.
- **Scanning a PDF** with `--ocr` downloads the language data from GitHub once.
- **Counting tokens** downloads a public vocabulary once. The request contains nothing about you or your text.

Each site and provider applies its own privacy policy. To avoid these connections, do not use the action. Local files and piped text are read on your computer.

## Uninstall

The executables do not install anything or change Windows settings. Delete the file, or the extracted `Eye-Desktop` folder. Saved snapshots are in `%LOCALAPPDATA%\eye`, delete that folder too. For a Python installation, run `uv tool uninstall eye-web-cli` or `pipx uninstall eye-web-cli`.

## Setup for the owner

1. Turn on two-factor authentication on GitHub and [apply to SignPath Foundation](https://signpath.org/apply).
2. After the approval, create the project `eye` on SignPath with the signing policy `release-signing`, link the GitHub build system and paste [artifact-configuration.xml](../.signpath/artifact-configuration.xml).
3. In the GitHub repository settings, open **Secrets and variables**, then **Actions**. Add the secret `SIGNPATH_API_TOKEN` and the variable `SIGNPATH_ORGANIZATION_ID`.
4. The next release waits up to three hours for your approval on SignPath. To turn signing off, delete the variable.

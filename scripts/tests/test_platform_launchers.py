from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class PlatformLauncherContractTests(unittest.TestCase):
    def test_macos_launcher_uses_browser_workspace_and_user_data(self) -> None:
        source = (ROOT / "scripts" / "start-macos.sh").read_text(encoding="utf-8")
        self.assertIn("Library/Application Support/LearnNote", source)
        self.assertIn("requirements.txt", source)
        self.assertIn("uvicorn app.main:app", source)
        self.assertIn('open "${URL}"', source)
        self.assertIn('PYTHONPATH="${ROOT}:${ROOT}/backend', source)
        self.assertNotIn("desktop/main.py", source)

    def test_linux_launcher_contract_remains_explicit(self) -> None:
        source = (ROOT / "scripts" / "start-linux.sh").read_text(encoding="utf-8")
        self.assertIn("XDG_DATA_HOME", source)
        self.assertIn("requirements.desktop.txt", source)
        self.assertIn("desktop/main.py", source)

    def test_windows_browser_entry_points_are_one_click(self) -> None:
        batch = (ROOT / "start-learnnote.bat").read_text(encoding="utf-8")
        powershell = (ROOT / "start-learnnote.ps1").read_text(encoding="utf-8")
        command = (ROOT / "start-learnnote.command").read_text(encoding="utf-8")
        self.assertIn("-OpenBrowser", batch)
        self.assertIn("[switch]$OpenBrowser", powershell)
        self.assertIn("open-browser-after-health.ps1", powershell)
        self.assertIn("start-macos.sh", command)

    def test_windows_browser_launcher_reuses_ready_service_and_rejects_port_conflicts(self) -> None:
        source = (ROOT / "start-learnnote.ps1").read_text(encoding="utf-8")

        self.assertIn("[ValidateRange(1, 65535)]", source)
        self.assertIn("function Get-LearnNoteHealthState", source)
        self.assertIn('health.service -eq "learnnote"', source)
        self.assertIn("Reusing it; no second backend will be started.", source)
        self.assertIn("No second backend was started.", source)
        self.assertIn("$backendExitCode = $LASTEXITCODE", source)
        port_check = source.index("if (Test-LocalPortOpen -PortNumber $Port)")
        runtime_step = source.index('Write-Step "Preparing local runtime"')
        self.assertLess(port_check, runtime_step)

    def test_windows_launcher_keeps_project_root_on_python_path(self) -> None:
        source = (ROOT / "start-desktop.ps1").read_text(encoding="utf-8")
        self.assertIn("PYTHONPATH", source)
        self.assertIn("$projectRoot", source)

    def test_browser_backend_resolves_desktop_credentials_and_checks_installed_versions(self) -> None:
        source = (ROOT / "start-backend.ps1").read_text(encoding="utf-8")
        call = source.index("& $python -m uvicorn app.main:app")
        self.assertLess(source.index("Push-Location $projectRoot"), call)
        self.assertIn("--app-dir $backendDir", source[call:])
        self.assertIn("--dry-run --no-index -r $Requirements", source)
        self.assertIn('Test-InstalledRequirements "requirements.txt"', source)


if __name__ == "__main__":
    unittest.main()

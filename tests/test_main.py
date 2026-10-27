import csv
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

import main
import personio
import toggl

ROOT = Path(__file__).resolve().parents[1]


class ImportProjectDiscoveryTests(unittest.TestCase):
    def setUp(self):
        (ROOT / "tmp").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT / "tmp")
        self.addCleanup(temp.cleanup)
        self.report = Path(temp.name) / "report.csv"
        with self.report.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "User",
                    "Email",
                    "Client",
                    "Project",
                    "Task",
                    "Description",
                    "Billable",
                    "Start date",
                    "Start time",
                    "End date",
                    "End time",
                    "Duration",
                ]
            )
            for hour, client, project in [
                (8, "SMGW", "SteuernAGW - 6ZE00050"),
                (9, "SMGW", "Gateway - 750"),
                (10, "METER", "M-eLS - 2ZE00030"),
                (11, "SYSAD", "sysadm"),
            ]:
                writer.writerow(
                    [
                        "",
                        "",
                        client,
                        project,
                        "",
                        "",
                        "No",
                        "2026-10-27",
                        f"{hour:02}:00:00",
                        "2026-10-27",
                        f"{hour + 1:02}:00:00",
                        "01:00:00",
                    ]
                )
        self.config = SimpleNamespace(
            EMAIL="user@example.com",
            PASSWORD="test-password",
            PROFILE_ID=42,
            TOGGL_WORKSPACE=1,
            TOGGL_EMAIL="user@example.com",
            TOGGL_PASSWORD="test-password",
            HOST="https://example.app.personio.com",
            ATTENDANCE_URL="https://example.app.personio.com/svc/attendance-api/v1/days",
            LOGIN_URL="https://login.personio.com",
            COMPANY_HASH="test-state",
            NON_APPROVABLE=(),
        )
        self.projects = [
            {"id": {"id": "1234"}, "name": "750 Smart Meter Gateway", "parentProjectId": None},
            {"id": {"id": "5678"}, "name": "6ZE00050 Steuern", "parentProjectId": None},
        ]
        self.session = Mock(spec=requests.Session)
        self.session.cookies = requests.cookies.RequestsCookieJar()
        self.session.post.return_value = Mock(status_code=200)
        self.session.post.return_value.json.return_value = {
            "data": {"trackableProjects": {"projectsList": self.projects}}
        }
        self.session.put.return_value = Mock(status_code=204, headers={}, text="")
        self.approve = Mock()

    def run_import(self, *args):
        with (
            patch.dict(sys.modules, {"config": SimpleNamespace(CONFIG=self.config)}),
            patch.object(sys, "argv", ["main.py", *args]),
            patch.object(personio, "login", return_value={"ATHENA_SESSION": "test-session"}),
            patch.object(requests, "Session", return_value=self.session),
            patch.object(toggl, "get_detailed_report_csv", return_value=str(self.report)),
            patch.object(personio, "approve_zeiterfassung_dashboard", self.approve),
        ):
            runpy.run_path(str(ROOT / "main.py"), run_name="__main__")

    def test_config_supports_employee_project_discovery(self):
        config = main.Config(**vars(self.config))
        with patch.dict(sys.modules, {"config": SimpleNamespace(CONFIG=config)}):
            self.assertIs(main.require_config(None), config)

    def test_login_only_does_not_query_projects(self):
        with self.assertRaises(SystemExit) as error:
            self.run_import("login")
        self.assertEqual(error.exception.code, 0)
        self.session.post.assert_not_called()
        self.session.put.assert_not_called()
        self.approve.assert_not_called()

    def test_import_uses_live_projects(self):
        self.run_import()
        self.session.post.assert_called_once()
        self.session.put.assert_called_once()
        periods = self.session.put.call_args.kwargs["json"]["periods"]
        self.assertEqual([p["project_id"] for p in periods], ["5678", "1234", None, None])
        self.assertEqual(periods[0]["comment"], "[SteuernAGW - 6ZE00050]")
        self.approve.assert_called_once()
        self.session.close.assert_called_once()

    def test_query_failure_aborts_before_any_upload_or_approval(self):
        self.session.post.return_value.json.return_value = {"errors": [{"message": "Denied"}]}
        with self.assertRaises(SystemExit) as error:
            self.run_import()
        self.assertEqual(error.exception.code, 1)
        self.session.put.assert_not_called()
        self.approve.assert_not_called()
        self.session.close.assert_called_once()

    def test_valid_empty_project_list_imports_without_project_assignments(self):
        self.session.post.return_value.json.return_value = {
            "data": {"trackableProjects": {"projectsList": []}}
        }
        self.run_import()
        periods = self.session.put.call_args.kwargs["json"]["periods"]
        self.assertEqual([p["project_id"] for p in periods], [None] * 4)

    def test_duplicate_codes_abort_before_any_upload_or_approval(self):
        self.projects.append({"id": {"id": "9999"}, "name": "750 Duplicate code"})
        with self.assertRaises(SystemExit) as error:
            self.run_import()
        self.assertEqual(error.exception.code, 1)
        self.session.put.assert_not_called()
        self.approve.assert_not_called()


if __name__ == "__main__":
    unittest.main()

import unittest

import toggl


def entry(mapping, client="", project=""):
    return toggl.TogglTimeEntry(
        mapping, client, project, "", "2026-10-27", "08:00:00", "2026-10-27", "09:00:00"
    )


class ProjectMappingTests(unittest.TestCase):
    def test_extracts_modern_numeric_and_legacy_internal_codes(self):
        for name, code in [
            ("6ZE00050 Steuern aus dem SMGW", "6ZE00050"),
            ("  2ZE00020 Produktionsmanagement", "2ZE00020"),
            ("5P167850 (NPorts)", "5P167850"),
            ("750 Smart Meter Gateway", "750"),
            ("750", "750"),
            ("Z2E15 Breitbandpowerline", "Z2E15"),
            ("Z2SEGAL SE Gerätegeschäft allgemein", "Z2SEGAL"),
            ("6ZE00070_BPL-Operationalisierung", "6ZE00070"),
            ("6ZE00050-Steuern", "6ZE00050"),
            ("6ze00050 Steuern", "6ZE00050"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(toggl.extract_internal_project_id(name), code)

    def test_does_not_treat_description_as_internal_code(self):
        for name in ["", "   ", "General administration", "Project 750", "SMGW development"]:
            with self.subTest(name=name):
                self.assertIsNone(toggl.extract_internal_project_id(name))

    def test_builds_mapping_from_personio_names_and_keeps_subprojects(self):
        projects = [
            {"id": {"id": "1234"}, "name": "750 Smart Meter Gateway", "parentProjectId": None},
            {"id": {"id": "5678"}, "name": " 6ZE00050 Steuern ", "parentProjectId": {"id": "1234"}},
            {"id": {"id": "9999"}, "name": "General administration", "parentProjectId": None},
        ]
        self.assertEqual(
            toggl.project_mapping_from_personio_projects(projects),
            (("1234", "750", "750 Smart Meter Gateway"), ("5678", "6ZE00050", "6ZE00050 Steuern")),
        )
        self.assertEqual(toggl.project_mapping_from_personio_projects([]), ())

    def test_rejects_duplicate_internal_codes_in_different_projects(self):
        with self.assertRaisesRegex(ValueError, "750"):
            toggl.project_mapping_from_personio_projects(
                [
                    {"id": {"id": "1234"}, "name": "750 Gateway"},
                    {"id": {"id": "5678"}, "name": "750 Another gateway"},
                ]
            )

    def test_matches_codes_in_toggl_client_or_project(self):
        mapping = (("1234", "750", "Gateway"), ("5678", "6ZE00050", "Steuern"))
        for client, project, expected in [
            ("SMGW", "SteuernAGW - 6ZE00050", "5678"),
            ("SMGW - 750", "Development", "1234"),
            ("SMGW", "Gateway [750]", "1234"),
            ("SMGW", "6ze00050_Steuern", "5678"),
            ("750", "750 Gateway", "1234"),
            ("SYSAD", "sysadm", None),
        ]:
            with self.subTest(client=client, project=project):
                self.assertEqual(entry(mapping, client, project).proj_toggl2personio(), expected)

    def test_numeric_codes_do_not_match_inside_other_identifiers(self):
        mapping = (("1234", "750", "Gateway"),)
        for project in ["1750 Development", "7500 Production", "ABC750", "750ABC", "5P167500"]:
            with self.subTest(project=project):
                self.assertIsNone(entry(mapping, project=project).proj_toggl2personio())

    def test_ambiguous_matches_fail_instead_of_using_list_order(self):
        mapping = (("1234", "750", "Gateway"), ("5678", "6ZE00050", "Steuern"))
        for candidate in [mapping, tuple(reversed(mapping))]:
            with (
                self.subTest(mapping=candidate),
                self.assertRaisesRegex(ValueError, "Ambiguous"),
            ):
                entry(candidate, "750 Gateway", "Steuern - 6ZE00050").proj_toggl2personio()


if __name__ == "__main__":
    unittest.main()

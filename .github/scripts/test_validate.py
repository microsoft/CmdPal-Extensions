# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

import validate


MISSING = object()


class ValidateUnlistedWarningTests(unittest.TestCase):
    def _create_extension(
        self,
        root: pathlib.Path,
        listed: object = MISSING,
        *,
        compact: bool = False,
    ) -> pathlib.Path:
        folder = root / "extensions" / "author" / "extension-name"
        folder.mkdir(parents=True)
        (folder / "icon.png").write_bytes(b"icon")
        data = {
            "id": "author.extension-name",
        }
        if listed is not MISSING:
            data["listed"] = listed
        data.update(
            {
                "title": "Extension",
                "shortDescription": "Test extension",
                "description": "Test extension",
                "author": {"name": "Author"},
                "icon": "icon.png",
                "installSources": [
                    {"type": "winget", "id": "Author.Extension"}
                ],
            }
        )
        manifest = folder / "extension.json"
        manifest.write_text(
            json.dumps(
                data,
                indent=None if compact else 2,
                separators=(",", ":") if compact else None,
            ),
            encoding="utf-8",
        )
        return manifest

    def _validate_manifest(
        self,
        root: pathlib.Path,
        listed: object = MISSING,
    ) -> tuple[list[str], list[str]]:
        manifest = self._create_extension(root, listed)
        return validate.validate_extension(
            manifest.parent,
            validate.load_schema(),
            {},
            skip_network=True,
        )

    def _run_main(
        self,
        manifest: pathlib.Path,
        *,
        root: pathlib.Path,
        github_actions: str,
    ) -> tuple[int, str, str, str]:
        explicit_summary = root / "explicit-summary.md"
        step_summary = root / "step-summary.md"
        stdout = io.StringIO()
        with (
            mock.patch.object(validate, "REPO_ROOT", root),
            mock.patch.object(
                validate, "EXTENSIONS_DIR", root / "extensions"
            ),
            mock.patch.object(
                sys,
                "argv",
                [
                    "validate.py",
                    str(manifest),
                    "--skip-network",
                    "--summary",
                    str(explicit_summary),
                ],
            ),
            mock.patch.dict(
                "os.environ",
                {
                    "GITHUB_ACTIONS": github_actions,
                    "GITHUB_STEP_SUMMARY": str(step_summary),
                },
            ),
            contextlib.redirect_stdout(stdout),
        ):
            exit_code = validate.main()

        return (
            exit_code,
            stdout.getvalue(),
            explicit_summary.read_text(encoding="utf-8"),
            step_summary.read_text(encoding="utf-8"),
        )

    def test_warns_only_when_listed_is_explicitly_false(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            errors, warnings = self._validate_manifest(root, False)
            self.assertEqual(errors, [])
            self.assertEqual(len(warnings), 1)
            self.assertIn(validate.UNLISTED_WARNING, warnings[0])

        for listed in (MISSING, True, "false", 0, None):
            with self.subTest(listed=listed):
                with tempfile.TemporaryDirectory() as temp_dir:
                    root = pathlib.Path(temp_dir)
                    _, warnings = self._validate_manifest(root, listed)
                    self.assertEqual(warnings, [])

    def test_finds_listed_line_in_pretty_and_compact_json(self):
        for compact, expected_line in ((False, 3), (True, 1)):
            with self.subTest(compact=compact):
                with tempfile.TemporaryDirectory() as temp_dir:
                    root = pathlib.Path(temp_dir)
                    manifest = self._create_extension(
                        root, False, compact=compact
                    )
                    self.assertEqual(
                        validate._find_json_property_line(manifest, "listed"),
                        expected_line,
                    )

    def test_main_emits_annotation_and_retains_both_summaries(self):
        for compact, expected_line in ((False, 3), (True, 1)):
            with self.subTest(compact=compact):
                with tempfile.TemporaryDirectory() as temp_dir:
                    root = pathlib.Path(temp_dir)
                    manifest = self._create_extension(
                        root, False, compact=compact
                    )

                    exit_code, output, summary, step_summary = self._run_main(
                        manifest,
                        root=root,
                        github_actions="true",
                    )

                    self.assertEqual(exit_code, 0)
                    self.assertIn(
                        "::warning "
                        "file=extensions/author/extension-name/extension.json,"
                        f"line={expected_line},"
                        "title=Extension omitted from public gallery::",
                        output,
                    )
                    self.assertIn(validate.UNLISTED_WARNING, output)
                    self.assertIn(validate.UNLISTED_WARNING, summary)
                    self.assertIn(validate.UNLISTED_WARNING, step_summary)

    def test_main_does_not_annotate_outside_github_actions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            manifest = self._create_extension(root, False)

            exit_code, output, summary, step_summary = self._run_main(
                manifest,
                root=root,
                github_actions="false",
            )

            self.assertEqual(exit_code, 0)
            self.assertNotIn("::warning ", output)
            self.assertIn(validate.UNLISTED_WARNING, output)
            self.assertIn(validate.UNLISTED_WARNING, summary)
            self.assertIn(validate.UNLISTED_WARNING, step_summary)


if __name__ == "__main__":
    unittest.main()

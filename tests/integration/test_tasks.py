"""Tests for KiCad command construction."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from kaicad.kicad.tasks import export_netlist, export_pdf, run_erc


def assert_kicad_command(run_mock, expected_command):
    run_mock.assert_called_once_with(
        expected_command,
        check=True,
        capture_output=True,
        text=True,
    )


def test_run_erc_builds_expected_command():
    schematic = Path("/test/schematic.kicad_sch")
    expected_report = Path("/test/schematic.erc.txt")

    with (
        patch("kaicad.kicad.tasks.check_kicad_cli", return_value=(True, "9.0.0")),
        patch("kaicad.kicad.tasks.subprocess.run") as run_mock,
    ):
        run_erc(schematic)

    assert_kicad_command(
        run_mock,
        [
            "kicad-cli",
            "sch",
            "erc",
            str(schematic),
            "-o",
            str(expected_report),
            "--format",
            "report",
        ],
    )


def test_export_netlist_builds_expected_command():
    schematic = Path("/test/circuit.kicad_sch")
    expected_netlist = Path("/test/circuit.net")

    with (
        patch("kaicad.kicad.tasks.check_kicad_cli", return_value=(True, "9.0.0")),
        patch("kaicad.kicad.tasks.subprocess.run") as run_mock,
    ):
        export_netlist(schematic)

    assert_kicad_command(
        run_mock,
        [
            "kicad-cli",
            "sch",
            "export",
            "netlist",
            str(schematic),
            "-o",
            str(expected_netlist),
        ],
    )


def test_export_pdf_builds_expected_command():
    schematic = Path("/test/design.kicad_sch")
    expected_pdf = Path("/test/design.pdf")

    with (
        patch("kaicad.kicad.tasks.check_kicad_cli", return_value=(True, "9.0.0")),
        patch("kaicad.kicad.tasks.subprocess.run") as run_mock,
    ):
        export_pdf(schematic)

    assert_kicad_command(
        run_mock,
        [
            "kicad-cli",
            "sch",
            "export",
            "pdf",
            str(schematic),
            "-o",
            str(expected_pdf),
        ],
    )


def test_commands_replace_existing_file_extensions():
    with tempfile.TemporaryDirectory() as temporary_directory:
        schematic = Path(temporary_directory) / "legacy.sch"
        schematic.touch()

        with (
            patch("kaicad.kicad.tasks.check_kicad_cli", return_value=(True, "9.0.0")),
            patch("kaicad.kicad.tasks.subprocess.run") as run_mock,
        ):
            run_erc(schematic)
            assert "legacy.erc.txt" in str(run_mock.call_args.args[0])

            export_netlist(schematic)
            assert "legacy.net" in str(run_mock.call_args.args[0])

            export_pdf(schematic)
            assert "legacy.pdf" in str(run_mock.call_args.args[0])


def test_commands_raise_when_kicad_cli_is_unavailable():
    schematic = Path("/test/design.kicad_sch")

    with patch(
        "kaicad.kicad.tasks.check_kicad_cli",
        return_value=(False, "command not found"),
    ):
        for command in (run_erc, export_netlist, export_pdf):
            try:
                command(schematic)
            except FileNotFoundError as error:
                assert "command not found" in str(error)
            else:
                raise AssertionError(f"{command.__name__} did not reject a missing kicad-cli")

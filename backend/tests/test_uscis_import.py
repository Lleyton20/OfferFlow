"""USCIS H-1B import hardening: header variants, merging, errors, idempotence.

All fixtures are small hand-written CSVs with invented example employers —
no real USCIS counts are committed anywhere.
"""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "import_uscis_h1b.py"
_spec = importlib.util.spec_from_file_location("import_uscis_h1b", SCRIPT)
uscis = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(uscis)

SEED = {
    "source": "curated seed — verify on posting",
    "employers": [
        {
            "company": "Google",
            "aliases": ["Alphabet", "Google LLC", "Google Cloud"],
            "approvals": None,
            "year": None,
            "source": "curated seed — verify on posting",
        },
        {
            "company": "Microsoft",
            "aliases": [],
            "approvals": None,
            "year": None,
            "source": "curated seed — verify on posting",
        },
    ],
}

CANONICAL = (
    "Fiscal Year,Employer (Petitioner) Name,Petitioner City,Initial Approval,"
    "Initial Denial,Continuing Approval,Continuing Denial\n"
)


def _write(tmp_path, text, name="h1b.csv"):
    path = tmp_path / name
    path.write_text(text)
    return path


def _by_company(dataset):
    return {e["company"]: e for e in dataset["employers"]}


def test_canonical_hub_layout_with_denials_and_city_rows(tmp_path):
    path = _write(
        tmp_path,
        CANONICAL
        + '2024,EXAMPLE CORP,Seattle,"1,000",10,234,5\n'
        + "2024,EXAMPLE CORP,Austin,3,0,2,0\n"
        + "2024,ZERO LLC,Nowhere,0,4,0,0\n",
    )
    dataset, report = uscis.import_csv(path)
    example = _by_company(dataset)["EXAMPLE CORP"]
    assert example["approvals"] == 1239
    assert example["denials"] == 15
    assert example["initial_approvals"] == 1003
    assert example["continuing_approvals"] == 236
    assert example["initial_denials"] == 10
    assert example["continuing_denials"] == 5
    assert example["year"] == 2024
    assert example["source"] == "USCIS H-1B Employer Data Hub"
    assert "ZERO LLC" not in _by_company(dataset)  # zero approvals: dropped
    assert report.employers_dropped_zero_approvals == 1
    assert report.rows_read == report.rows_used == 3
    assert report.errors == []


@pytest.mark.parametrize(
    "header,row",
    [
        # Renamed employer + plural count headers, reordered.
        (
            "Employer Name,Continuing Approvals,Initial Approvals,Fiscal Year\n",
            "Example Corp,5,10,2024\n",
        ),
        # Petitioner name, no year column (labeled via --year).
        ("Petitioner Name,Initial Approval,Continuing Approval\n", "Example Corp,10,5\n"),
        # Total-only layout.
        ("Company,Total Approvals,Total Denials,Year\n", "Example Corp,15,2,2024\n"),
        # Petition-category breakdown instead of initial/continuing.
        (
            "Employer,New Employment Approval,Change of Employer Approval,"
            "Continuation Approval,New Employment Denial,Fiscal Year\n",
            "Example Corp,6,4,5,1,2024\n",
        ),
    ],
)
def test_header_alias_variants(tmp_path, header, row):
    dataset, report = uscis.import_csv(_write(tmp_path, header + row), year=2024)
    example = _by_company(dataset)["Example Corp"]
    assert example["approvals"] == 15
    assert example["year"] == 2024
    assert report.errors == []


def test_category_and_total_columns_never_double_count(tmp_path):
    # Initial/continuing present alongside categories and a total: only the
    # canonical split counts.
    path = _write(
        tmp_path,
        "Fiscal Year,Employer,Initial Approval,Continuing Approval,"
        "New Employment Approval,Total Approvals\n"
        "2024,Example Corp,10,5,10,15\n",
    )
    dataset, _ = uscis.import_csv(path)
    assert _by_company(dataset)["Example Corp"]["approvals"] == 15


def test_tab_delimited_with_preamble_and_fy_years(tmp_path):
    path = _write(
        tmp_path,
        "H-1B Employer Data Hub export\n"
        "Generated for fiscal year review\n"
        "Fiscal Year\tEmployer (Petitioner) Name\tInitial Approval\tContinuing Approval\n"
        "FY2024\tExample Corp\t10\t5\n",
    )
    dataset, report = uscis.import_csv(path)
    assert _by_company(dataset)["Example Corp"]["approvals"] == 15
    assert _by_company(dataset)["Example Corp"]["year"] == 2024
    assert report.preamble_rows == 2


def test_name_variants_merge_by_normalization(tmp_path):
    path = _write(
        tmp_path,
        CANONICAL
        + "2024,EXAMPLE CORP,Seattle,10,0,0,0\n"
        + "2024,Example Corporation,Austin,5,0,0,0\n"
        + '2024,"Example, Inc.",Denver,1,0,0,0\n',
    )
    dataset, _ = uscis.import_csv(path)
    employers = dataset["employers"]
    assert len(employers) == 1
    assert employers[0]["approvals"] == 16


def test_alias_variants_merge_into_canonical_seed_employer(tmp_path):
    path = _write(
        tmp_path,
        CANONICAL
        + "2024,GOOGLE LLC,Mountain View,100,2,50,1\n"
        + "2024,Alphabet Inc.,Mountain View,10,0,0,0\n",
    )
    dataset, report = uscis.import_csv(path, existing=SEED)
    by_company = _by_company(dataset)
    google = by_company["Google"]
    assert google["approvals"] == 160
    assert google["denials"] == 3
    assert "Alphabet" in google["aliases"]
    assert report.name_variants_merged == 1
    # Microsoft was not in the file: preserved as labeled seed, no counts.
    microsoft = by_company["Microsoft"]
    assert microsoft["approvals"] is None
    assert "curated seed" in microsoft["source"]
    assert report.employers_preserved == 1


def test_replace_drops_preserved_entries(tmp_path):
    path = _write(tmp_path, CANONICAL + "2024,GOOGLE LLC,Mountain View,100,2,50,1\n")
    dataset, report = uscis.import_csv(path, existing=SEED, preserve_existing=False)
    assert [e["company"] for e in dataset["employers"]] == ["Google"]
    assert report.employers_preserved == 0


def test_most_recent_fiscal_year_wins_never_summed(tmp_path):
    path = _write(
        tmp_path,
        CANONICAL
        + "2023,Example Corp,Seattle,500,5,100,2\n"
        + "2024,Example Corp,Seattle,10,1,5,0\n",
    )
    dataset, report = uscis.import_csv(path)
    example = _by_company(dataset)["Example Corp"]
    assert (example["approvals"], example["year"]) == (15, 2024)
    assert report.rows_superseded_older_year == 1
    assert report.fiscal_years == [2023, 2024]

    dataset_2023, report_2023 = uscis.import_csv(path, year=2023)
    example_2023 = _by_company(dataset_2023)["Example Corp"]
    assert (example_2023["approvals"], example_2023["year"]) == (600, 2023)
    assert report_2023.rows_filtered_by_year == 1


def test_malformed_rows_reported_and_skipped(tmp_path):
    path = _write(
        tmp_path,
        CANONICAL
        + "2024,Example Corp,Seattle,10,0,5,0\n"  # line 2: ok
        + "2024,Broken LLC,Nowhere,abc,0,1,0\n"  # line 3: bad count
        + "2024,,Nowhere,1,0,1,0\n"  # line 4: no employer
        + "2024,Negative LLC,Nowhere,-3,0,1,0\n"  # line 5: negative
        + "notayear,Bad Year LLC,Nowhere,1,0,1,0\n"  # line 6: bad year
        + "2024,Blank Counts LLC,Nowhere,,0,,0\n",  # line 7: blanks read as 0
    )
    dataset, report = uscis.import_csv(path)
    assert _by_company(dataset)["Example Corp"]["approvals"] == 15
    assert len(report.errors) == 4
    assert any("line 3" in e and "Broken LLC" in e for e in report.errors)
    assert any("line 4" in e for e in report.errors)
    assert any("line 5" in e for e in report.errors)
    assert any("line 6" in e for e in report.errors)
    assert report.blank_counts == 2


def test_unrecognized_file_raises_with_headers_seen(tmp_path):
    path = _write(tmp_path, "Foo,Bar\n1,2\n")
    with pytest.raises(uscis.ImportFileError, match="Could not find"):
        uscis.import_csv(path)


def test_cli_dry_run_writes_nothing_and_strict_aborts(tmp_path, capsys):
    csv_path = _write(
        tmp_path, CANONICAL + "2024,Example Corp,Seattle,10,0,5,0\n2024,Bad LLC,X,oops,0,1,0\n"
    )
    output = tmp_path / "out.json"
    assert uscis.main([str(csv_path), "--output", str(output), "--dry-run"]) == 0
    assert not output.exists()
    assert "Dry run" in capsys.readouterr().out

    assert uscis.main([str(csv_path), "--output", str(output), "--strict"]) == 1
    assert not output.exists()

    assert uscis.main([str(csv_path), "--output", str(output)]) == 0
    assert json.loads(output.read_text())["employers"][0]["approvals"] == 15

    assert uscis.main([str(tmp_path / "missing.csv")]) == 2


def test_reimport_is_byte_identical(tmp_path):
    csv_path = _write(
        tmp_path,
        CANONICAL
        + "2024,GOOGLE LLC,Mountain View,100,2,50,1\n"
        + "2024,Alphabet Inc.,Mountain View,10,0,0,0\n"
        + "2024,Example Corp,Seattle,10,1,5,0\n",
    )
    output = tmp_path / "h1b_employers.json"
    output.write_text(json.dumps(SEED, indent=2) + "\n")
    assert uscis.main([str(csv_path), "--output", str(output)]) == 0
    first = output.read_bytes()
    assert uscis.main([str(csv_path), "--output", str(output)]) == 0
    assert output.read_bytes() == first  # idempotent, aliases included
    companies = [e["company"] for e in json.loads(first)["employers"]]
    assert companies == ["Google", "Example Corp", "Microsoft"]

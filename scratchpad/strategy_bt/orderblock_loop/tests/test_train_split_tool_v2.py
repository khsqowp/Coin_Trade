from datetime import datetime, timedelta
import hashlib
from pathlib import Path
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import research_paths
import train_split_tool_v2 as tool


@pytest.fixture
def files(monkeypatch):
    with tempfile.TemporaryDirectory(dir=research_paths.REPO_ROOT / "scratchpad") as temp:
        base = Path(temp)
        target = base / "hdd"
        target.mkdir()
        link = base / "trading_data"
        link.symlink_to(target)
        monkeypatch.setattr(research_paths, "TRADING_DATA_ROOT", link)
        monkeypatch.setattr(research_paths, "TRADING_DATA_TARGET", target)
        monkeypatch.setattr(tool, "TRADING_DATA_TARGET", target)
        monkeypatch.setenv("TRADING_DATA_DIR", str(link))
        panel = tool.PANELS[0]
        monkeypatch.setattr(tool, "PANELS", (panel,))
        source = link / "external/equities" / panel.source
        source.parent.mkdir(parents=True)
        (link / "cache").mkdir()
        output = link / tool.OUTPUT_DIR / panel.filename
        yield source, output


def _input(source, dates=None):
    cutoff = tool.CUTOFF
    dates = dates or [cutoff - timedelta(days=1), cutoff, cutoff + timedelta(days=1), cutoff]
    pq.write_table(pa.table({"date": dates, "ticker": ["SPY", "QQQ", "SPY", "VTI"],
                             "value": [1.0, 2.0, 987654321.0, 876543219.0]}), source,
                   use_dictionary=True, row_group_size=4)


def test_mixed_group_writes_only_train_design_rows_and_summary(files, capsys):
    import json

    source, output = files
    _input(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    assert tool.main() == 0
    stdout, stderr = capsys.readouterr()
    assert stderr == ""
    assert json.loads(stdout) == {"rows": 2, "max_date": "2018-10-26",
                                  "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}
    result = pq.ParquetFile(output)
    assert result.read()["value"].to_pylist() == [1.0, 2.0]
    assert result.metadata.row_group(0).column(2).statistics is None
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_exception_text_and_embedded_test_value_are_never_printed(files, monkeypatch, capsys):
    source, output = files
    _input(source)

    def fail(*args):
        raise ValueError("987654321 private synthetic value")

    monkeypatch.setattr(tool, "_write_selected", fail)
    assert tool.main() == 1
    assert capsys.readouterr() == ("", "TRAIN_SPLIT_FAILED\n")
    assert not output.exists()


def test_parent_replaced_with_link_cannot_redirect_source_fd(files, monkeypatch):
    source, output = files
    _input(source)
    original = tool._source

    def replace(stack, parent, filename):
        pinned = source.parent.with_name("pinned")
        source.parent.rename(pinned)
        unrelated = pinned.with_name("unrelated")
        unrelated.mkdir()
        (unrelated / filename).write_bytes(b"not a parquet")
        source.parent.symlink_to(unrelated, target_is_directory=True)
        return original(stack, parent, filename)

    monkeypatch.setattr(tool, "_source", replace)
    assert tool.split()[0]["rows"] == 2
    assert output.is_file()


def test_parent_replaced_with_link_cannot_redirect_output_fd(files, monkeypatch):
    source, output = files
    _input(source)
    original = tool._stage

    def replace(stack, reader, panel, fd):
        pinned = output.parent.with_name("pinned")
        output.parent.rename(pinned)
        unrelated = pinned.with_name("unrelated")
        unrelated.mkdir()
        output.parent.symlink_to(unrelated, target_is_directory=True)
        assert not (unrelated / panel.filename).exists()
        return original(stack, reader, panel, fd)

    monkeypatch.setattr(tool, "_stage", replace)
    with pytest.raises(OSError):
        tool.split()
    assert not output.exists()
    pinned = output.parent.with_name("pinned")
    assert not (pinned / output.name).exists()
    assert not list(pinned.iterdir())


def test_existing_child_symlink_rejected_and_existing_destination_preserved(files):
    source, output = files
    target = source.with_name("data.parquet")
    _input(target)
    source.symlink_to(target)
    with pytest.raises(OSError):
        tool.split()
    assert not output.exists()
    source.rename(source.with_name("rejected-link"))
    target.rename(source)
    output.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        tool.split()
    assert output.read_bytes() == b"existing"


def test_date_timestamp_must_be_midnight_and_unambiguous(files):
    source, output = files
    midnight = datetime(2018, 10, 26)
    _input(source, [midnight, midnight, midnight + timedelta(hours=1), midnight])
    with pytest.raises(ValueError):
        tool.split()
    assert not output.exists()


def test_ks200_kr_etf_and_fred_follow_confirmed_schema():
    kr_etf, ks200, fred = tool.PANELS[1:]
    assert kr_etf.columns == ("date", "code", "open", "high", "low", "close", "volume")
    assert ks200.columns == ("date", "code", "open", "high", "low", "close")
    assert ks200.ids == {"KS200"}
    assert fred.id_column == "series"
    batch = pa.record_batch({"date": pa.array([tool.KS200_START - timedelta(days=1),
                                               tool.KS200_START, tool.CUTOFF]),
                             "code": ["KS200", "KS200", "KS11"]})
    assert tool._filter(batch, ks200)["date"].to_pylist() == [tool.KS200_START]


def test_published_file_is_verified_open_inode(files, monkeypatch):
    import os

    source, output = files
    _input(source)
    real_link = tool.os.link
    observed = []

    def record(source_fd, name, **kwargs):
        fd = int(source_fd.rsplit("/", 1)[1])
        stat = os.fstat(fd)
        observed.append((stat.st_dev, stat.st_ino))
        return real_link(source_fd, name, **kwargs)

    monkeypatch.setattr(tool.os, "link", record)
    tool.split()
    assert observed == [(output.stat().st_dev, output.stat().st_ino)]

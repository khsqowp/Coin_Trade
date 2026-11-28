from datetime import timedelta
from pathlib import Path
import tempfile
from unittest.mock import Mock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import research_paths
import train_split_tool as split


@pytest.fixture
def panel_paths(monkeypatch):
    with tempfile.TemporaryDirectory(dir=research_paths.REPO_ROOT / "scratchpad") as directory:
        base = Path(directory)
        hdd = base / "hdd"
        hdd.mkdir()
        root = base / "trading_data"
        root.symlink_to(hdd, target_is_directory=True)
        monkeypatch.setattr(research_paths, "TRADING_DATA_ROOT", root)
        monkeypatch.setattr(research_paths, "TRADING_DATA_TARGET", hdd)
        monkeypatch.setenv("TRADING_DATA_DIR", str(root))
        panel = split.PANELS[0]
        monkeypatch.setattr(split, "PANELS", (panel,))
        source = root / "external/equities" / panel.source
        source.parent.mkdir(parents=True)
        output = root / split.OUTPUT_DIR / panel.filename
        (root / "cache").mkdir()
        yield source, output


def table(dates, symbols):
    return pa.table({"date": pa.array(dates, type=pa.date32()),
                     "ticker": pa.array(symbols, type=pa.string()),
                     "value": [float(i) for i in range(len(dates))]})


def write(path, data, **options):
    pq.write_table(data, path, **{"use_dictionary": False, **options})


def test_safe_groups_publish_only_requested_rows_and_no_value_statistics(panel_paths):
    source, output = panel_paths
    cutoff = split.CUTOFF
    inputs = table([cutoff - timedelta(days=1), cutoff, cutoff + timedelta(days=1), cutoff],
                   ["SPY", "QQQ", "SPY", "VTI"])
    write(source, inputs, row_group_size=1)
    before = source.read_bytes()
    report, = split.split()
    result = pq.ParquetFile(output)
    assert result.read()["ticker"].to_pylist() == ["SPY", "QQQ"]
    assert result.metadata.row_group(0).column(2).statistics is None
    assert report == {"rows": 2, "max_date": cutoff.isoformat(),
                      "sha256": split.hashlib.sha256(output.read_bytes()).hexdigest()}
    assert source.read_bytes() == before
    assert not list(output.parent.glob("*.partial"))


@pytest.mark.parametrize("kind", ["mixed_date", "mixed_id", "dictionary", "missing_stats", "null", "ambiguous_date"])
def test_unsafe_footer_never_calls_value_decoder(panel_paths, monkeypatch, kind):
    source, output = panel_paths
    cutoff = split.CUTOFF
    days = [cutoff, cutoff]
    ids = ["SPY", "SPY"]
    options = {}
    if kind == "mixed_date":
        days[1] += timedelta(days=1)
    if kind == "mixed_id":
        ids[1] = "VTI"
    if kind == "dictionary":
        options["use_dictionary"] = ["value"]
    if kind == "missing_stats":
        options["write_statistics"] = False
    if kind == "null":
        days[1] = None
    data = table(days, ids)
    if kind == "ambiguous_date":
        data = data.cast(pa.schema([("date", pa.timestamp("ms")), ("ticker", pa.string()),
                                    ("value", pa.float64())]))
    write(source, data, **options)
    blocked = Mock(side_effect=AssertionError("value decoding invoked"))
    monkeypatch.setattr(pq.ParquetFile, "read_row_groups", blocked)
    with pytest.raises(ValueError):
        split.split()
    blocked.assert_not_called()
    assert not output.exists()


def test_invalid_environment_and_child_link_fail_before_open(panel_paths, monkeypatch):
    source, _ = panel_paths
    alternate = source.with_name("other.parquet")
    write(alternate, table([split.CUTOFF], ["SPY"]))
    source.symlink_to(alternate)
    unopened = Mock(side_effect=AssertionError("footer opened"))
    monkeypatch.setattr(pq, "ParquetFile", unopened)
    with monkeypatch.context() as env:
        env.setenv("TRADING_DATA_DIR", "/wrong")
        with pytest.raises(RuntimeError, match="TRADING_DATA_DIR"):
            split.split()
    with pytest.raises(RuntimeError, match="symlink"):
        split.split()
    unopened.assert_not_called()


def test_existing_output_and_partial_write_do_not_overwrite_or_publish(panel_paths, monkeypatch, capsys):
    source, output = panel_paths
    write(source, table([split.CUTOFF], ["SPY"]))
    output.parent.mkdir(parents=True)
    output.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        split.split()
    assert output.read_bytes() == b"existing"
    output.rename(output.with_suffix(".baseline"))

    def partial(_table, stream, **_options):
        stream.write(b"partial")
        raise OSError("private input value")

    monkeypatch.setattr(pq, "write_table", partial)
    assert split.main() == 1
    assert capsys.readouterr() == ("", "")
    assert not output.exists()
    assert len(list(output.parent.glob("*.partial"))) == 1


def test_ks11_projection_has_no_value_columns():
    panel = split.PANELS[2]
    assert panel.columns == ("code", "date")
    assert panel.ids == {"KS11"}


def test_batch_does_not_publish_after_later_destination_collision(panel_paths):
    _, output = panel_paths
    output.parent.mkdir(parents=True)
    first = output.with_name(".first.partial")
    second = output.with_name(".second.partial")
    occupied = output.with_name("occupied.parquet")
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    occupied.write_bytes(b"existing")
    with pytest.raises(OSError):
        split._publish_batch([((first, {}), output), ((second, {}), occupied)])
    assert not output.exists()
    assert first.read_bytes() == b"first"
    assert second.read_bytes() == b"second"
    assert occupied.read_bytes() == b"existing"


def test_lock_prevents_footer_open(panel_paths, monkeypatch):
    source, _ = panel_paths
    write(source, table([split.CUTOFF], ["SPY"]))
    lock = research_paths.TRADING_DATA_ROOT / "cache/.heavy.lock"
    lock.write_text("other owner")
    unopened = Mock(side_effect=AssertionError("footer opened"))
    monkeypatch.setattr(pq, "ParquetFile", unopened)
    with pytest.raises(FileExistsError):
        split.split()
    unopened.assert_not_called()
    assert lock.read_text() == "other owner"

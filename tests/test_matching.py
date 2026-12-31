# -*- coding: utf-8 -*-
"""Network-free matching tests."""

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import playlist_updater as pu  # noqa: E402


def make_channel(tvg_id: str, name: str, url: str) -> pu.Channel:
    return pu.Channel(
        extinf_idx=0,
        url_idx=0,
        extra_idxs=[],
        tvg_id=tvg_id,
        name=name,
        url=url,
    )


def base_source() -> pu.SourceData:
    src = pu.SourceData()
    src.by_channel["ShowTV.tr"] = [
        {
            "channel": "ShowTV.tr",
            "feed": "SD",
            "quality": "1080p",
            "labels": [],
            "url": "http://tr.example/show.m3u8",
        }
    ]
    src.by_channel["ShowTV.pr"] = [
        {
            "channel": "ShowTV.pr",
            "feed": "SD",
            "quality": "1080p",
            "labels": [],
            "url": "http://pr.example/show.m3u8",
        }
    ]
    src.by_name[("TR", "showtv")] = "ShowTV.tr"
    src.by_name[("PR", "showtv")] = "ShowTV.pr"
    return src


def test_no_cross_country_match() -> None:
    src = base_source()
    ch = make_channel("ShowTV.tr@SD", "Show TV", "http://tr.example/show.m3u8")
    keys = pu.resolve_keys(ch, src, allow_name=True)
    assert keys == ["ShowTV.tr"], keys

    args = argparse.Namespace(name_match=True, siblings=False, max_candidates=10)
    urls = [c["url"] for c in pu.gather_candidates(ch, src, args)]
    assert all("pr.example" not in u for u in urls), urls


def test_name_match_is_off_by_default() -> None:
    src = base_source()
    ch = make_channel("ShowTV.tr@SD", "Show TV", "http://tr.example/show.m3u8")
    assert pu.resolve_keys(ch, src, allow_name=False) == ["ShowTV.tr"]


def test_name_match_requires_country() -> None:
    src = base_source()
    ch = make_channel("", "Show TV", "http://tr.example/show.m3u8")
    assert pu.resolve_keys(ch, src, allow_name=True) == []


def test_ambiguous_names_are_ignored() -> None:
    channels = [
        {"id": "A.tr", "name": "Show TV", "country": "TR"},
        {"id": "B.tr", "name": "Show TV", "country": "TR"},
    ]
    index = pu.build_name_index(channels)
    assert ("TR", "showtv") not in index


def test_unique_name_is_indexed() -> None:
    channels = [{"id": "ShowTV.tr", "name": "Show TV", "country": "TR"}]
    index = pu.build_name_index(channels)
    assert index[("TR", "showtv")] == "ShowTV.tr"


def test_same_feed_is_preferred() -> None:
    src = pu.SourceData()
    src.by_channel["ShowTV.tr"] = [
        {
            "channel": "ShowTV.tr",
            "feed": "SD",
            "quality": "1080p",
            "labels": [],
            "url": "http://tr.example/sd1080.m3u8",
        },
        {
            "channel": "ShowTV.tr",
            "feed": "HD",
            "quality": "720p",
            "labels": [],
            "url": "http://tr.example/hd720.m3u8",
        },
    ]
    args = argparse.Namespace(name_match=False, siblings=False, max_candidates=10)
    ch = make_channel("ShowTV.tr@HD", "Show TV", "http://tr.example/old.m3u8")
    cands = pu.gather_candidates(ch, src, args)
    assert cands[0]["feed"] == "HD", cands


def test_keyword_guard() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / "other.m3u").write_text("#EXTM3U\n", encoding="utf-8")
        (base / "update-test.m3u").write_text("#EXTM3U\n", encoding="utf-8")

        old_config = pu.PLAYLIST_CONFIG
        pu.PLAYLIST_CONFIG = base / "playlist.txt"
        try:
            chosen = pu.find_target_playlist(None, base)
            assert chosen.name == "update-test.m3u", chosen
        finally:
            pu.PLAYLIST_CONFIG = old_config


def test_keyword_guard_refuses_other_playlists() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / "other.m3u").write_text("#EXTM3U\n", encoding="utf-8")

        old_config = pu.PLAYLIST_CONFIG
        pu.PLAYLIST_CONFIG = base / "playlist.txt"
        try:
            try:
                pu.find_target_playlist(None, base)
            except SystemExit:
                pass
            else:
                raise AssertionError("a playlist without the keyword must be rejected")
        finally:
            pu.PLAYLIST_CONFIG = old_config


def test_remove_dead_is_on_by_default() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        old_settings = pu.SETTINGS_FILE
        pu.SETTINGS_FILE = Path(tmp) / "settings.txt"
        try:
            assert pu.parse_args([]).remove_dead is True
            assert pu.parse_args(["--no-remove-dead"]).remove_dead is False
            assert pu.parse_args(["--remove-dead"]).remove_dead is True
        finally:
            pu.SETTINGS_FILE = old_settings


def test_settings_file_can_disable_remove_dead() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / "settings.txt").write_text("remove_dead = false\n", encoding="utf-8")
        old_settings = pu.SETTINGS_FILE
        pu.SETTINGS_FILE = base / "settings.txt"
        try:
            assert pu.load_settings()["remove_dead"] is False
            assert pu.parse_args([]).remove_dead is False
            assert pu.parse_args(["--remove-dead"]).remove_dead is True
        finally:
            pu.SETTINGS_FILE = old_settings


def test_render_removes_dead_channel_block() -> None:
    text = (
        "#EXTM3U\n"
        '#EXTINF:-1 tvg-id="A.tr",A\n'
        "http://a.example/live.m3u8\n"
        '#EXTINF:-1 tvg-id="B.tr",B\n'
        "http://b.example/live.m3u8\n"
    )
    lines, channels = pu.parse_playlist(text)
    change = pu.Change(channels[0], "DEAD")
    change.action = "REMOVE"
    out, applied = pu.render(lines, [change], argparse.Namespace())
    assert len(applied) == 1
    assert "A.tr" not in out and "http://a.example/live.m3u8" not in out
    assert "B.tr" in out and "http://b.example/live.m3u8" in out


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for test in tests:
        test()
        print(f"OK  {test.__name__}")
    print(f"\n{len(tests)} tests passed.")

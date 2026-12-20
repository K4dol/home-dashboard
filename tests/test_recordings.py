import pytest

from homedash.recordings import RecordingsError, byte_range, pair_clips, parse_path


def test_byte_range():
    assert byte_range(None, 100) is None
    assert byte_range("bytes=0-", 100) == (0, 99)
    assert byte_range("bytes=10-19", 100) == (10, 19)
    assert byte_range("bytes=90-500", 100) == (90, 99)
    assert byte_range("bytes=-10", 100) == (90, 99)
    for bad in ("bytes=100-", "bytes=20-10", "bytes=-", "items=0-1", "bytes=0-1,5-6"):
        with pytest.raises(ValueError):
            byte_range(bad, 100)


def test_pair_clips_matches_thumb_of_same_lens():
    names = [
        "Kamaroschka_00_20260917070510.mp4",
        "Kamaroschka_00_20260917070515.jpg",
        "Kamaroschka_01_20260917070510.mp4",
        "Kamaroschka_01_20260917070517.jpg",
        "Kamaroschka_00_20260917080000.mp4",
        "Thumbs.db",
    ]
    clips = pair_clips(names, "2026/09/17")
    assert [(c["lens"], c["start"], c["thumb"]) for c in clips] == [
        (0, "2026-09-17T07:05:10", "2026/09/17/Kamaroschka_00_20260917070515.jpg"),
        (1, "2026-09-17T07:05:10", "2026/09/17/Kamaroschka_01_20260917070517.jpg"),
        # Kein Bild in den 30 s nach dem Start
        (0, "2026-09-17T08:00:00", None),
    ]


@pytest.mark.parametrize(
    "path",
    [
        "../2026/09/17/Kamaroschka_00_20260917070510.mp4",
        "2026/09/17/../../users.json",
        "@Recycle/2026/09/17/Kamaroschka_00_20260917070510.mp4",
        "2026/09/17/Kamaroschka_00_20260917070510.exe",
        "2026\\09\\17\\Kamaroschka_00_20260917070510.mp4",
    ],
)
def test_parse_path_rejects_everything_else(path):
    with pytest.raises(RecordingsError):
        parse_path(path)


def test_recordings_need_camera(as_kind):
    assert as_kind.get("/api/recordings/days").status_code == 403


def test_recordings_without_nas(logged_in):
    assert logged_in.get("/api/recordings/days").json() == {"configured": False, "days": []}
    r = logged_in.get("/api/recordings/file/2026/09/17/Kamaroschka_00_20260917070510.mp4")
    assert r.status_code == 424

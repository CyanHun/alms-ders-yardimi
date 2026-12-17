from desktop import store
from desktop.modules import trust


def test_store_selects_latest_verified_asset():
    def release(v, digest="sha256:" + "a" * 64):
        name = f"modul-gsb-pulse-{v}.zip"
        return dict(tag_name="modules", assets=[dict(name=name, size=100, digest=digest,
                    browser_download_url=store.PREFIX + "modules/" + name)])

    rows = [release("1.10.0"), release("1.9.0"), release("2.0.0", "")]
    assert store.catalog(rows)["gsb-pulse"]["version"] == "1.10.0"


def test_permission_tracks_changes_and_revocation(tmp_path):
    folder = tmp_path / "extensions" / "example"
    folder.mkdir(parents=True)
    code = folder / "main.py"
    code.write_bytes(b"pass")
    assert not trust.trusted(folder)
    trust.grant(folder)
    assert trust.trusted(folder)
    code.write_bytes(b"pass\n")
    assert not trust.trusted(folder)
    trust.grant(folder)
    trust.grant(folder, False)
    assert not trust.trusted(folder)

"""Tests for build_manuscript.py:  python -m pytest tools"""
import json
import re

import pytest

import build_manuscript as bm

CONFIG = {
    "slug": "testnovel",
    "label": "Test Novel Transcription",
    "attribution": ["© DDNP", "Manuscript images © Victoria and Albert Museum, London."],
    "canvases": [
        {"name": "TNWN01", "label": "TN_WN_01", "transcription": "TNWN01.jpg",
         "manuscript": {"vam": "2012FG0001", "label": "Manuscript (V&A, folio 1 recto)"}},
        {"name": "TNWN02", "label": "TN_WN_02", "manuscript": {"vam": "2012FG0002"}},
    ],
}
VAM_SIZES = {"2012FG0001": (5440, 4080), "2012FG0002": (4000, 3000)}


def info(width=2500, height=1875):
    return {"width": width, "height": height,
            "sizes": [{"width": 313, "height": 234}, {"width": 156, "height": 117}, {"width": 78, "height": 59}]}


def resolved(manifest):
    """The manifest as GitHub Pages serves it (Liquid expanded)."""
    return json.loads(json.dumps(manifest).replace(bm.LIQUID, bm.BASE))


# --- Config ---------------------------------------------------------------

def test_valid_config_passes():
    bm.validate_config(CONFIG)


@pytest.mark.parametrize("change, message", [
    ({"slug": "bad slug"}, "slug"),
    ({"canvases": [{"name": "A", "label": "A"}]}, "transcription"),
    ({"canvases": [{"name": "A", "label": "A", "transcription": "a.jpg"},
                   {"name": "a", "label": "a", "transcription": "b.jpg"}]}, "used twice"),
    ({"canvases": [{"name": "A", "label": "A", "manuscript": {"label": "x"}}]}, "vam"),
    ({"label": ""}, "label"),
])
def test_invalid_config_is_refused(change, message):
    with pytest.raises(bm.ConfigError, match=message):
        bm.validate_config({**CONFIG, **change})


# --- IDs shared with the site and the annotation editor -------------------

def test_canvas_and_list_ids_follow_the_existing_convention():
    # As in the published Hard Times manifest
    assert bm.BASE + bm.canvas_path("HardTimesTranscription", "HTWN01") == \
        "https://dickensnotes.github.io/dickens-annotations/canvas/img/derivatives/iiif/HardTimesTranscription/HTWN01.json"
    # The editor's listUrlForCanvas lowercases the canvas name
    assert bm.list_name("HTWNMems") == "htwnmems-list.json"


def test_list_file_matches_the_published_template():
    text = bm.list_file_text("https://example.org/canvas/X.json")
    assert text.startswith('---\ncanvas_id: "https://example.org/canvas/X.json"\n---\n')
    assert 'where: "canvas", page.canvas_id | sort: "order"' in text


# --- Manifest -------------------------------------------------------------

def test_manifest_layers_lists_and_sizes():
    manifest = resolved(bm.build_manifest(CONFIG, {"TNWN01": info()}, VAM_SIZES))
    first, second = manifest["sequences"][0]["canvases"]

    assert first["@id"] == bm.BASE + "canvas/img/derivatives/iiif/testnovel/TNWN01.json"
    assert (first["width"], first["height"]) == (2500, 1875)
    # Manuscript under the transcription
    assert [i["resource"]["label"] for i in first["images"]] == ["Manuscript (V&A, folio 1 recto)", "Transcription"]
    assert all(i["on"] == first["@id"] for i in first["images"])
    assert first["images"][0]["resource"]["service"]["@id"] == bm.VAM + "2012FG0001"
    assert first["images"][1]["resource"]["service"]["@id"] == bm.BASE + "img/derivatives/iiif/testnovel/TNWN01"
    assert first["thumbnail"].endswith("/TNWN01/full/156,/0/default.jpg")
    assert first["otherContent"][0]["@id"] == bm.BASE + "annotations/tnwn01-list.json"

    # Manuscript only: the canvas takes the photograph's size
    assert (second["width"], second["height"]) == (4000, 3000)
    assert [i["resource"]["@id"] for i in second["images"]] == [bm.VAM + "2012FG0002/full/full/0/default.jpg"]
    assert second["otherContent"][0]["@id"] == bm.BASE + "annotations/tnwn02-list.json"

    assert manifest["requiredStatement"]["value"]["en"] == [
        "© DDNP<br>Manuscript images © Victoria and Albert Museum, London."]


def test_manifest_text_is_a_jekyll_page():
    text = bm.manifest_text(bm.build_manifest(CONFIG, {"TNWN01": info()}, VAM_SIZES))
    assert text.startswith("---\nlayout: none\n---\n{")
    assert "{{ '/' | absolute_url }}canvas/" in text


def test_existing_canvases_cannot_be_dropped():
    existing = bm.manifest_text(bm.build_manifest(CONFIG, {"TNWN01": info()}, VAM_SIZES))
    names = bm.existing_canvas_names(existing)
    assert names == ["TNWN01", "TNWN02"]
    bm.check_canvases_kept(names, CONFIG)
    with pytest.raises(bm.ConfigError, match="TNWN02"):
        bm.check_canvases_kept(names, {**CONFIG, "canvases": CONFIG["canvases"][:1]})


def test_existing_annonatate_manifest_canvas_names_are_read():
    annonatate = '---\ntitle: X\n---\n' + json.dumps({"sequences": [{"canvases": [
        {"@id": "https://dickensnotes.github.io/dickens-annotations/canvas/img/derivatives/iiif/x/EDWN01.json"}]}]})
    assert bm.existing_canvas_names(annonatate) == ["EDWN01"]


# --- Lists ----------------------------------------------------------------

def test_missing_lists_are_created_and_existing_ones_kept(tmp_path):
    (tmp_path / "_annotations").mkdir()
    kept = tmp_path / "_annotations" / "tnwn01-list.json"
    kept.write_text(bm.list_file_text(bm.BASE + bm.canvas_path("testnovel", "TNWN01")) + "kept")

    created = bm.ensure_lists(tmp_path, CONFIG)

    assert [p.name for p in created] == ["tnwn02-list.json"]
    assert kept.read_text().endswith("kept")


def test_a_list_belonging_to_another_canvas_is_refused(tmp_path):
    (tmp_path / "_annotations").mkdir()
    (tmp_path / "_annotations" / "tnwn01-list.json").write_text(bm.list_file_text("https://example.org/other.json"))
    with pytest.raises(bm.ConfigError, match="another canvas"):
        bm.ensure_lists(tmp_path, CONFIG)


# --- End to end -----------------------------------------------------------

def test_build_tiles_new_images_and_writes_everything(tmp_path, monkeypatch):
    from PIL import Image
    import yaml

    repo = tmp_path
    (repo / "_annotations").mkdir()
    (repo / "incoming" / "testnovel").mkdir(parents=True)
    Image.new("RGB", (800, 600), "white").save(repo / "incoming" / "testnovel" / "TNWN01.jpg")
    config_path = repo / "testnovel.yml"
    config_path.write_text(yaml.safe_dump(CONFIG))
    monkeypatch.setattr(bm, "fetch_vam_size", lambda vam_id: VAM_SIZES[vam_id])

    report = bm.build(config_path, repo)

    tiles = repo / "img/derivatives/iiif/testnovel/TNWN01"
    info_json = json.loads((tiles / "info.json").read_text())
    assert (info_json["width"], info_json["height"]) == (800, 600)
    assert info_json["@id"] == bm.BASE + "img/derivatives/iiif/testnovel/TNWN01"
    assert (tiles / "full/full/0/default.jpg").exists()
    assert not (repo / "incoming" / "testnovel").exists()  # emptied inbox removed

    text = (repo / "img/derivatives/iiif/testnovel/manifest.json").read_text()
    canvas = json.loads(re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S).replace(bm.LIQUID, bm.BASE))["sequences"][0]["canvases"][0]
    assert (canvas["width"], canvas["height"]) == (800, 600)
    thumb = canvas["thumbnail"].split("/full/")[1].split("/")[0]
    assert (tiles / "full" / thumb).is_dir()  # the thumbnail size was actually made

    assert sorted(p.name for p in (repo / "_annotations").iterdir()) == ["tnwn01-list.json", "tnwn02-list.json"]
    assert any(line.startswith("Tiled TNWN01.jpg") for line in report)

    # A second run (no new images) keeps the tiles and changes nothing
    before = text
    bm.build(config_path, repo)
    assert (repo / "img/derivatives/iiif/testnovel/manifest.json").read_text() == before


def test_build_explains_a_missing_image(tmp_path, monkeypatch):
    import yaml
    config_path = tmp_path / "testnovel.yml"
    config_path.write_text(yaml.safe_dump(CONFIG))
    monkeypatch.setattr(bm, "fetch_vam_size", lambda vam_id: VAM_SIZES[vam_id])
    with pytest.raises(bm.ConfigError, match="Upload TNWN01.jpg to incoming/testnovel/"):
        bm.build(config_path, tmp_path)


def test_a_missing_or_broken_config_is_explained(tmp_path):
    with pytest.raises(bm.ConfigError, match="There is no .*nosuchslug.yml: check the slug"):
        bm.load_config(tmp_path / "nosuchslug.yml")
    broken = tmp_path / "broken.yml"
    broken.write_text("slug: [unclosed\n")
    with pytest.raises(bm.ConfigError, match="not valid YAML"):
        bm.load_config(broken)


def test_config_file_must_be_named_after_its_slug(tmp_path):
    import yaml
    config_path = tmp_path / "other.yml"
    config_path.write_text(yaml.safe_dump(CONFIG))
    with pytest.raises(bm.ConfigError, match="name the file testnovel.yml"):
        bm.build(config_path, tmp_path)

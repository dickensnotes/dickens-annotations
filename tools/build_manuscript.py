"""Build a manuscript's IIIF images, manifest and annotation lists.

    python tools/build_manuscript.py manuscripts/<slug>.yml

Reads the manuscript's config (see manuscripts/README.md) and:

1. Tiles each new transcription image found in incoming/<slug>/ into
   img/derivatives/iiif/<slug>/<canvas>/ (static IIIF Image API tiles, as
   Annonatate's convert_images workflows made), moving the original to
   <canvas>/full/full/0/default.jpg.
2. Writes img/derivatives/iiif/<slug>/manifest.json: one canvas per config
   entry, with the V&A manuscript photograph (if any) under the
   transcription (if any), and a link to the canvas's annotation list.
3. Creates _annotations/<canvas>-list.json for any canvas that has none.
   The public viewer and the annotation editor find annotations through
   these lists.

Safe to run again: canvas IDs come from the slug and canvas names, so they
never change, and it refuses to drop a canvas the manifest already has
(annotations on it would lose their page).
"""
import argparse
import json
import re
import shutil
import sys
import urllib.request
from pathlib import Path

import yaml

BASE = "https://dickensnotes.github.io/dickens-annotations/"
# Manifests are Jekyll pages, so IDs are written relative to the site
LIQUID = "{{ '/' | absolute_url }}"
VAM = "https://framemark.vam.ac.uk/collections/"
IIIF_DIR = "img/derivatives/iiif"
NAME = re.compile(r"^[A-Za-z0-9_-]+$")
THUMB_MIN_WIDTH = 150


class ConfigError(Exception):
    pass


# --- Config ---------------------------------------------------------------

def load_config(path):
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"There is no {path.as_posix()}: check the slug, or add that file to your branch.")
    try:
        config = yaml.safe_load(path.read_text())
    except yaml.YAMLError as error:
        raise ConfigError(f"{path.name} is not valid YAML: {error}") from None
    validate_config(config)
    return config


def validate_config(config):
    if not isinstance(config, dict):
        raise ConfigError("The config must be a YAML mapping.")
    for key in ("slug", "label", "canvases"):
        if not config.get(key):
            raise ConfigError(f"Missing '{key}'.")
    if not NAME.match(config["slug"]):
        raise ConfigError(f"slug '{config['slug']}' may use only letters, digits, - and _.")
    seen = set()
    for i, canvas in enumerate(config["canvases"], 1):
        name = canvas.get("name")
        if not name or not NAME.match(name):
            raise ConfigError(f"Canvas {i}: 'name' is required and may use only letters, digits, - and _.")
        if name.lower() in seen:
            raise ConfigError(f"Canvas name '{name}' is used twice (names are compared ignoring case).")
        seen.add(name.lower())
        if not canvas.get("label"):
            raise ConfigError(f"Canvas '{name}': 'label' is required.")
        if not canvas.get("transcription") and not canvas.get("manuscript"):
            raise ConfigError(f"Canvas '{name}': give a 'transcription' image, a 'manuscript', or both.")
        manuscript = canvas.get("manuscript")
        if manuscript is not None and not (isinstance(manuscript, dict) and manuscript.get("vam")):
            raise ConfigError(f"Canvas '{name}': 'manuscript' needs a 'vam' image ID.")


# --- IDs and names (shared with the DDNP site and annotation editor) ------

def canvas_path(slug, name):
    return f"canvas/{IIIF_DIR}/{slug}/{name}.json"


def image_path(slug, name):
    return f"{IIIF_DIR}/{slug}/{name}"


def list_name(name):
    """The annotation list for canvas NAME: the site lowercases the canvas name."""
    return f"{name.lower()}-list.json"


def list_file_text(canvas_id):
    """A list page: Jekyll gathers the canvas's annotations into it at build time."""
    return (
        "---\n"
        f'canvas_id: "{canvas_id}"\n'
        "---\n"
        '{% assign annotations = site.annotations | where: "canvas", page.canvas_id | sort: "order" | map: "content" %}\n'
        "{\n"
        '"@context": "http://iiif.io/api/presentation/2/context.json",\n'
        '"id": "{{ site.url }}{{ site.baseurl }}{{page.url}}",\n'
        '"type": "oa:AnnotationList",\n'
        '"resources": [{{ annotations | join: ","}}] }\n'
    )


# --- Images ---------------------------------------------------------------

def tile_image(src, repo, slug, name):
    """Make static IIIF tiles for SRC and move it to full/full/0/default.jpg."""
    from iiif.static import IIIFStatic

    dst = repo / IIIF_DIR / slug
    out = dst / name
    if out.exists():
        shutil.rmtree(out)
    dst.mkdir(parents=True, exist_ok=True)
    IIIFStatic(prefix=BASE + f"{IIIF_DIR}/{slug}", dst=str(dst)).generate(str(src), identifier=name)
    full = out / "full" / "full" / "0"
    full.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), full / "default.jpg")


def read_info(repo, slug, name):
    path = repo / image_path(slug, name) / "info.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def thumbnail_size(info):
    """Smallest pre-made size at least THUMB_MIN_WIDTH wide (tiles only exist for listed sizes)."""
    widths = sorted(s["width"] for s in info.get("sizes", []))
    wide = [w for w in widths if w >= THUMB_MIN_WIDTH]
    if wide:
        return f"{wide[0]},"
    return f"{widths[-1]}," if widths else "full"


def fetch_vam_size(vam_id):
    with urllib.request.urlopen(f"{VAM}{vam_id}/info.json", timeout=30) as response:
        info = json.load(response)
    return info["width"], info["height"]


# --- Manifest -------------------------------------------------------------

def build_manifest(config, transcriptions, vam_sizes):
    """The manifest as a dict.

    transcriptions: canvas name -> its info.json (canvases with a transcription)
    vam_sizes: V&A image ID -> (width, height)
    """
    slug = config["slug"]
    manifest = {
        "@context": "http://iiif.io/api/presentation/2/context.json",
        "@id": f"{LIQUID}{IIIF_DIR}/{slug}/manifest.json",
        "@type": "sc:Manifest",
        "label": config["label"],
    }
    if config.get("description"):
        manifest["description"] = config["description"]
    manifest["viewingDirection"] = "left-to-right"
    if config.get("rights"):
        manifest["rights"] = config["rights"]
    if config.get("attribution"):
        lines = config["attribution"]
        text = "<br>".join(lines) if isinstance(lines, list) else str(lines)
        manifest["requiredStatement"] = {"label": {"en": ["Attribution"]}, "value": {"en": [text]}}
    if config.get("citation"):
        manifest["metadata"] = [
            {"label": {"en": ["MLA Citation: "]}, "value": {"en": [config["citation"]]}}
        ]
    manifest["sequences"] = [
        {"@type": "sc:Sequence", "canvases": [
            build_canvas(slug, canvas, transcriptions.get(canvas["name"]), vam_sizes)
            for canvas in config["canvases"]
        ]}
    ]
    return manifest


def build_canvas(slug, canvas, info, vam_sizes):
    name = canvas["name"]
    cid = LIQUID + canvas_path(slug, name)
    images_base = LIQUID + image_path(slug, name)
    manuscript = canvas.get("manuscript")

    if info:
        width, height = info["width"], info["height"]
        thumbnail = f"{images_base}/full/{thumbnail_size(info)}/0/default.jpg"
    else:
        width, height = vam_sizes[manuscript["vam"]]
        thumbnail = f"{VAM}{manuscript['vam']}/full/200,/0/default.jpg"

    # Later images draw on top: the manuscript goes under the transcription
    images = []
    if manuscript:
        vam_id = manuscript["vam"]
        vw, vh = vam_sizes[vam_id]
        resource = {
            "@id": f"{VAM}{vam_id}/full/full/0/default.jpg",
            "@type": "dctypes:Image",
            "label": manuscript.get("label", "Manuscript (V&A)"),
            "format": "image/jpeg",
            "width": vw,
            "height": vh,
            "service": {
                "@context": "http://iiif.io/api/image/2/context.json",
                "@id": f"{VAM}{vam_id}",
                "profile": "http://iiif.io/api/image/2/level1.json",
            },
        }
        images.append(painting(f"{images_base}/annotation/manuscript.json", resource, cid))
    if info:
        resource = {
            "@id": f"{images_base}/full/full/0/default.jpg",
            "@type": "dctypes:Image",
            "format": "image/jpeg",
            "height": height,
            "width": width,
            "service": {
                "@context": "http://iiif.io/api/image/2/context.json",
                "@id": images_base,
                "profile": "http://iiif.io/api/image/2/level0.json",
            },
            "label": "Transcription",
        }
        images.append(painting(f"{images_base}/annotation/1.json", resource, cid))

    return {
        "@id": cid,
        "@type": "sc:Canvas",
        "label": canvas["label"],
        "thumbnail": thumbnail,
        "height": height,
        "width": width,
        "images": images,
        "otherContent": [
            {"@id": f"{LIQUID}annotations/{list_name(name)}", "@type": "sc:AnnotationList", "label": ""}
        ],
    }


def painting(annotation_id, resource, canvas_id):
    return {
        "@id": annotation_id,
        "@type": "oa:Annotation",
        "motivation": "sc:painting",
        "resource": resource,
        "on": canvas_id,
    }


def manifest_text(manifest):
    return "---\nlayout: none\n---\n" + json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def existing_canvas_names(text):
    """Canvas names in an existing manifest (Annonatate's or ours)."""
    body = re.sub(r"^---\n.*?\n---\n", "", text, count=1, flags=re.S)
    manifest = json.loads(body)
    return [c["@id"].rsplit("/", 1)[1].removesuffix(".json")
            for c in manifest["sequences"][0]["canvases"]]


def check_canvases_kept(existing_names, config):
    kept = {c["name"] for c in config["canvases"]}
    dropped = [n for n in existing_names if n not in kept]
    if dropped:
        raise ConfigError(
            "The config leaves out canvases the manifest already has: " + ", ".join(dropped)
            + ". Annotations on them would lose their page. Add them back (same names)."
        )


# --- Lists ----------------------------------------------------------------

def ensure_lists(repo, config):
    """Create missing list files; return the paths created."""
    created = []
    for canvas in config["canvases"]:
        canvas_id = BASE + canvas_path(config["slug"], canvas["name"])
        path = repo / "_annotations" / list_name(canvas["name"])
        if path.exists():
            match = re.search(r'canvas_id:\s*"([^"]*)"', path.read_text())
            if not match or match.group(1) != canvas_id:
                raise ConfigError(
                    f"{path.relative_to(repo)} already exists for another canvas "
                    f"({match.group(1) if match else 'unknown'}). Rename canvas '{canvas['name']}'."
                )
            continue
        path.write_text(list_file_text(canvas_id))
        created.append(path)
    return created


# --- Main -----------------------------------------------------------------

def build(config_path, repo):
    config = load_config(config_path)
    slug = config["slug"]
    if Path(config_path).stem != slug:
        raise ConfigError(f"{Path(config_path).name} has slug '{slug}': name the file {slug}.yml.")
    manifest_path = repo / IIIF_DIR / slug / "manifest.json"
    if manifest_path.exists():
        check_canvases_kept(existing_canvas_names(manifest_path.read_text()), config)

    incoming = repo / "incoming" / slug
    transcriptions, report = {}, []
    for canvas in config["canvases"]:
        name, filename = canvas["name"], canvas.get("transcription")
        if not filename:
            continue
        src = incoming / filename
        if src.exists():
            tile_image(src, repo, slug, name)
            report.append(f"Tiled {filename} as {name}")
        info = read_info(repo, slug, name)
        if info is None:
            raise ConfigError(
                f"Canvas '{name}': no image to tile. Upload {filename} to incoming/{slug}/."
            )
        transcriptions[name] = info

    vam_sizes = {}
    for canvas in config["canvases"]:
        if canvas.get("manuscript"):
            vam_id = canvas["manuscript"]["vam"]
            if vam_id not in vam_sizes:
                vam_sizes[vam_id] = fetch_vam_size(vam_id)

    manifest = build_manifest(config, transcriptions, vam_sizes)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(manifest_text(manifest))
    report.append(f"Wrote {manifest_path.relative_to(repo)} ({len(config['canvases'])} canvases)")
    for path in ensure_lists(repo, config):
        report.append(f"Created {path.relative_to(repo)}")
    if incoming.exists() and not any(incoming.iterdir()):
        incoming.rmdir()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("config", help="manuscripts/<slug>.yml")
    parser.add_argument("--repo", default=".", help="the dickens-annotations checkout (default: .)")
    args = parser.parse_args(argv)
    try:
        for line in build(args.config, Path(args.repo)):
            print(line)
    except ConfigError as error:
        sys.exit(f"Not built: {error}")


if __name__ == "__main__":
    main()

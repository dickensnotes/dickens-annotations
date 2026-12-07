# Adding a manuscript

Each file here describes one manuscript: its title, credits and pages. The
**Build manuscript** action turns that file and the uploaded transcription
images into what the site and the annotation editor need:

- zoomable IIIF tiles in `img/derivatives/iiif/<slug>/<canvas>/`
- the manifest, `img/derivatives/iiif/<slug>/manifest.json`
- an empty annotation list for each page, `_annotations/<canvas>-list.json`
  (a page's published annotations appear on the site only through its list)

Use the same steps to add pages to a manuscript, change its credits, or add
V&A photographs under existing transcriptions.

## Steps

All of this is done on github.com; nothing needs installing.

1. **Start a branch.** On the repository's main page, open the branch menu,
   type a name such as `manuscript/edwin-drood`, and choose *Create branch*.
   Do everything below on that branch, never on `main`.
2. **Write the config.** In `manuscripts/`, choose *Add file → Create new file*,
   name it `<slug>.yml` and fill it in (see below). Commit it to your branch.
3. **Upload the images.** On your computer, put the transcription JPEGs in
   a folder named after the slug, and put that folder inside one named
   `incoming`. On the repository's main page (on your branch), choose
   *Add file → Upload files* and drag the `incoming` folder in; GitHub keeps
   the folders. The file names must match the `transcription:` lines in the
   config. Commit to your branch. (The web uploader takes files up to 25 MB.)
4. **Run the action.** Under *Actions → Build manuscript → Run workflow*,
   pick your branch in *Use workflow from*, type the slug, and run it.
   When it finishes, its summary lists what it made, or says what to fix.
   Fix that on your branch and run it again.
5. **Open the pull request.** The summary has a *Create pull request* link.
   Check the files it lists, then merge with *Create a merge commit*.

The action deletes the uploaded images from `incoming/` once it has tiled
them, so that folder is empty on `main`.

## The config

```yaml
slug: HardTimesTranscription          # folder name; letters, digits, - and _
label: Hard Times Transcription       # title shown in the viewer
description: Transcriptions of the Working Notes for ...   # optional
rights: https://creativecommons.org/licenses/by-nc-sa/4.0/  # optional
attribution:                          # optional; one line each
  - © Digital Dickens Notes Project (DDNP) 2023
  - Manuscript images © Victoria and Albert Museum, London.
citation: Dickens, Charles. '<i>Hard Times</i> Working Notes,' ...  # optional
canvases:                             # one per page, in reading order
  - name: HTWN01                      # the page's permanent ID
    label: HT_WN_01                   # shown under the page in the viewer
    transcription: HTWN01.jpg         # file uploaded to incoming/<slug>/
    manuscript:                       # optional V&A photograph, shown underneath
      vam: 2012FG2679                 # V&A image ID
      label: Manuscript (V&A, Forster MS 163, folio 2 recto)
```

A page needs a `transcription`, a `manuscript`, or both. A page with only a
manuscript photograph takes the photograph's size.

`edwindroodtranscriptions.yml` is a complete example.

## Never rename

**Never change a `slug` or a canvas `name` once a manuscript is published.**
They make up the page IDs that every annotation points to; renaming one
leaves its annotations with no page. Labels, credits and descriptions can
change freely. The action refuses to remove a page that the manifest
already has, for the same reason.

Rotated or cropped V&A photographs (where the photograph does not line up
with the transcription) are not handled yet.

## For developers

The action runs `tools/build_manuscript.py`. To run it locally:

```bash
uv run --no-project --with iiif --with Pillow --with PyYAML python tools/build_manuscript.py manuscripts/<slug>.yml
uv run --no-project --with iiif --with Pillow --with PyYAML --with pytest python -m pytest tools
```

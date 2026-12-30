# Day 008: Dovran

An upload guard that trusts bytes, not filenames.

**The scene:** a customer uploads invoice.pdf. The name says PDF. The
first two bytes say MZ, a Windows program wearing a PDF name. Another
upload is called photo.png and opens with a script tag. A third looks
like a small zip, until it expands into a gigabyte, or holds a file
whose path climbs out of the folder you unzip it into.

Every app that accepts uploads meets these three. Most check the file
extension and stop there. The extension is the part the uploader
controls most easily.

Dovran is the check that sits before storage. Small enough to read in
one sitting, strict enough to matter.

## Run it

```bash
python3 dovran.py
python3 dovran.py --json
python3 dovran.py path/to/a/file.png
```

No installs, no network. Python 3.10+ standard library only. The demo
walks through twelve uploads: honest ones, a program in a PDF name, a
script in a PNG name, a path climbing out, a double extension, an SVG
with an event handler, three zips, and a file over the size limit.

## Use it in code

```python
from dovran import Policy, check

policy = Policy(allowed_kinds=("png", "jpeg", "pdf"), max_bytes=5_000_000)
verdict = check(upload.filename, upload.read(), policy)

if verdict.accepted:
    store(verdict.stored_name, data)   # a name you generated
else:
    refuse(verdict.reasons)            # plain reasons, safe to log
```

## What it checks

1. **The bytes, first.** Every format starts with magic bytes written
   by the format itself. PNG, JPEG, GIF, PDF, zip, Windows and Linux
   programs all announce themselves in the first few bytes. A user can
   rename a file in a second. Renaming does not change the bytes.
2. **Name against bytes.** If the name claims PDF and the bytes say
   program, the upload is refused. A mismatch is never innocent enough
   to store first and ask later.
3. **Active content hiding inside.** Script tags, PHP code, shell
   headers and inline event handlers have no business inside an
   invoice or a photo, whatever the extension says. SVG and HTML are
   refused by default for the same reason. They look like documents
   and act like programs in a browser.
4. **The name as an attack.** Paths, dot dot, null bytes, hidden
   names and double extensions are refused before they reach a disk.
5. **Inside the zip.** Dovran opens zip files in memory and inspects
   the entries. An entry path that climbs out of its folder, a program
   tucked inside, too many entries, or a small upload that expands
   far beyond its size all get refused. That last shape is the zip
   bomb, and it is cheap to spot before you unzip anything.
6. **Size and an allowed list.** Empty files, oversized files and
   kinds nobody agreed to accept do not get stored.

Accepted files get a stored name Dovran generates from a hash of the
contents plus the true extension. The user's filename never reaches
your disk, your URLs or another customer's browser. Same file, same
name, so duplicates are easy to spot.

## Honest limits

Dovran reads the start of a file and scans for known active patterns.
It is not an antivirus, and a clean verdict does not prove a file is
safe. A real deployment still stores uploads outside the web root or
in object storage, serves them with a safe content type and a
download disposition, scans them, and never executes anything a user
sent. Image re-encoding, PDF sanitising and malware scanning sit
behind this gate, not instead of it. The pattern list is a teaching
version of that wider defence.

## What I learned

The extension is a claim made by the least trusted person in the
system. The bytes are evidence. Checking the claim against the
evidence, looking inside archives before opening them on disk, and
generating your own stored name turns the upload button from a hole
in the wall into a door with a guard. That guard is about two hundred
lines, and most of it is deciding in advance what you will refuse.

## Tests

21 tests in `tests/test_dovran.py`, covering magic byte sniffing,
honest uploads, a program in a PDF name, a script in a PNG name, name
and byte mismatch, path and hidden and null byte names, double
extensions, SVG event handlers, size limits, the allowed list, clean
and hostile zips, the zip bomb shape, corrupt zips, and generated
stored names.

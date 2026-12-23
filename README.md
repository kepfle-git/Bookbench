# Bookbench

A desktop workbench for your KOReader books: fix chapter names, metadata, covers and blurbs, keep a
library on your computer in sync with your e-reader, and set up KOReader at your desk instead of on
the device.

![Bookbench library](docs/screenshots/library.png)

I built it for my Kobo Libra Colour, because I got tired of numbered chapters, missing blurbs and
doing everything in Calibre first. By now it does most of what I used Calibre for, plus a few things
that only make sense with KOReader.

Windows and Linux, English and German interface. Works with Kobo, Kindle and PocketBook running
KOReader (tested on a Kobo Libra Colour - reports from other devices are very welcome).

## What it does

### Fix your books

![Metadata with cover and blurb](docs/screenshots/metadata.png)

- **Table of contents**: names for chapters that only have numbers, suggested from the book text; rename entries and change their levels
- **Metadata**: title, subtitle, authors with sort names, series (also with numbers like 1.5), publisher, date, language, ISBN, tags and your own fields; edit many books at once
- **Covers and blurbs**: look them up at Google Books, Open Library and Apple Books (optionally Claude with your own key), compare the results, save them into the EPUB; drop a picture onto the cover
![Chapter names suggested from the book text](docs/screenshots/chapters.png)

![Look up metadata: compare the hits field by field](docs/screenshots/metadata_search.png)

- **EPUB check**: finds common problems and repairs them at the click of a button
- **Cleaner**: removes advertising lines at the end of chapters (e.g. download-site links)
- **Rename** books and folders by a scheme, on the computer and directly on the e-reader

### Library and e-reader

![E-reader: sync with the computer, backups, dictionaries](docs/screenshots/sync.png)

- **Library on your computer**: add books, organise them in folders like on your reader
- **PDF books** with metadata, series and cover, also in KOReader; **AZW3, AZW and MOBI** (without DRM) are converted to EPUB when you add them, the originals are kept
- **Sync** with the e-reader: new, changed, renamed and deleted books; conflicts are shown and wait for you
- **Book series**: overview with missing numbers and reading progress
- **Collections**: KOReader collections with series, number, cover and blurb of their own (with a small KOReader patch); stories inside anthologies as collection entries
- **Duplicates**: same book in several files or versions
- **Reading statistics** from KOReader: days, months, years, a calendar, per book
- **Backups** of your KOReader settings, also from one device type to another
- **Info panel** next to the library: cover, lines with Bookends-style tokens, blurb - laid out the way you like, with several templates it can switch between, and editable in place
- **Calibre import**: one-time import from a Calibre library (metadata.db) if you want to move away from it

![Collections with series, cover, blurb and stories from anthologies](docs/screenshots/collections.png)

![Reading statistics as a calendar](docs/screenshots/stats.png)

### Set up KOReader

![KOReader workbench: a Bookends change shows up in the page right away](docs/screenshots/workbench.gif)

- **KOReader workbench** (Linux, macOS, Windows): the desktop KOReader runs in the background with the settings of your e-reader and shows the page, the start screen or the sleep screen as a live picture
- **Bookends and Bookshelf**: settings pages for both plugins, every change shows up in the picture right away
- **Grimdark theme** for Bookshelf (because I read too much Warhammer 40k)
- **Extensions**: your installed patches and plugins with update check, on the reader and in the KOReader profile; browse the contrib list and GitHub for new ones
- **Dictionaries**: StarDict dictionaries for KOReader, edit entries, build them from any MediaWiki, find terms in your books that are still missing

![Bookshelf with the grimdark theme in the workbench](docs/screenshots/grimdark.png)

![Extensions: catalog of KOReader plugins and patches](docs/screenshots/extensions.png)

### KOReader patches

Bookbench comes with three user patches for KOReader. Bookbench installs them for you
(*Extensions*); every release also has them as separate files for `koreader/patches/` on your reader.
The subtitle and sleep screen patches work fine without Bookbench.

- **2-bookbench-subtitle**: subtitles and Calibre's custom columns straight from the EPUB, without
  `metadata.calibre` on the device. New token `%subtitle` for Bookshelf, `%calibre{name}` finds EPUB
  columns in Bookshelf and Bookends, and `[size=-6]` in Bookshelf's hero card starts a smaller line
  (e.g. title with a small subtitle below).
- **2-bookbench-collections**: collections with series, number, cover and description; a series of
  collections shows up like a folder in the collection list. And stories inside anthologies as
  collection entries - tap one and the anthology opens right at that story. You set these up in
  Bookbench's *Collections* area.
- **2-bookbench-screensaver**: the sleep screen picture moves next to the message instead of under it,
  so the cover isn't covered.

## Install

**Windows**: download `Bookbench_Setup_<version>.exe` from the
[releases](https://github.com/kepfle-git/Bookbench/releases) and run it. No administrator rights needed.
The setup is not signed yet, so SmartScreen will warn you: *More info* > *Run anyway*.

**Linux**: download the source code of the newest release (or clone the repository), then

```sh
./install.sh
```

This installs to `~/.local/share/bookbench` with a Python environment for the optional packages,
adds the command `bookbench` and a menu entry. Needs Python 3.9+ and Qt for Python (PySide6). If your
system has it (Arch: `sudo pacman -S pyside6`), it is used - Bookbench then looks like your other KDE
programs; otherwise install.sh installs PySide6-Essentials into the environment with pip (Debian/Ubuntu:
`python3-venv`). `./install.sh --uninstall` removes it.
For the KOReader workbench install the desktop KOReader (e.g. AUR `koreader-bin` or Flatpak `rocks.koreader.KOReader`). KOReader has no official Windows version; on Windows Bookbench uses the unofficial native port from [yiuf63/koreader-windows](https://github.com/yiuf63/koreader-windows/releases) (no WSL needed). *KOReader > Install or update KOReader* downloads it for you (on Linux the AppImage).

**Without installing**: `python3 start.py`; optional packages: `pip install -r requirements.txt`.

## First steps

1. *File > Open folder …*: the books folder of your e-reader (connected over USB) or any folder with EPUBs or PDFs.
2. The pictograms in the sidebar and the library show what is missing: chapter names, cover, blurb, series …
3. Fix what you want, *Ctrl+S* saves into the EPUB.
4. Want a library on your computer? *File > New library from e-reader …*, then the *E-reader* area keeps both in sync.

*Help* (F1) explains every area and setting.

## Updates

*Help > Check for updates*. Installed copies look for new releases at start (can be turned off in
*Settings > General > Updates*) and update themselves.

Settings live in `%APPDATA%\Bookbench` (Windows) or `~/.config/bookbench` (Linux).

## Privacy

No account, no telemetry; the text of your books never leaves the computer. Bookbench only contacts
Google Books, Open Library, Apple Books or Claude (with your own key) when you look something up, and
GitHub for the update check and the extensions (both can be turned off).

## About AI

Bookbench is vibe-coded: I'm not a developer, the code was written by Claude (Anthropic) over many
sessions. The ideas, the planning, the testing on my own books and devices and a lot of "no, not like
that" are mine. The code is all here under the GPL - read it, fork it, tell me what's broken.

## Building

The Windows setup is built by GitHub Actions from each release tag
([workflow](.github/workflows/windows-setup.yml)). By hand on Windows: `packaging\build_windows.bat installer`
(needs Python with the packages from `requirements.txt`, PyInstaller and Inno Setup 6).

## License

Bookbench is free software under the [GNU General Public License v3.0](LICENSE): you may use, share and
change it; changed versions you pass on must stay under the GPL. Components included in the Windows setup
keep their own licenses, see [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).

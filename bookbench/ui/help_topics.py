# -*- coding: utf-8 -*-
"""
help_topics.py - Texte der Hilfe (ohne Oberfläche; das Fenster steht in ui/help.py).

  THEMEN          (Elternthema, Kennung, Titel, Text), nur markiert (N_) - übersetzt wird beim Abruf,
                  damit ein Sprachwechsel ohne Neustart wirkt
  themen()        THEMEN übersetzt
  titel()         {kennung: übersetzter Titel}
  thema(bereich)  Kennung des Themas zu einem Bereich
  klartext(text, titel)   Text ohne Auszeichnung, Verweise als Titel (für die Suche)

Text: **fett**, Aufzählungen mit "-", [[kennung]] = Verweis auf ein anderes Thema (zeigt dessen Titel,
anklickbar). Die Kennungen sind die Bereiche des Hauptfensters bzw. feste Namen; "einst_<seite>" gehört
zur Seite <seite> des Einstellungsdialogs. Sie ändern sich mit der Sprache nicht.
"""
import re

from bookbench.i18n import N_, _

# (Elternthema, Kennung, Titel, Text)
THEMEN = [
    ("", "ueberblick", N_("Overview"), N_("""
Bookbench edits EPUB and KEPUB files (and the metadata and covers of PDFs, [[bibliothek_pdf]]) for KOReader: **chapter names** and levels in the table of contents, **blurbs**, **covers** and **metadata** (title, authors, series …). It also manages your own **dictionaries**, backs up the KOReader settings of the **e-reader** and shows a book in the **KOReader workbench** with the settings from the e-reader.

**Workflow**
- Open a folder (Ctrl+O): the books folder on the e-reader, a copy on the computer or the Calibre library.
- In **Table of contents** check the suggestions, change them if needed, apply them.
- In **Metadata** (with blurb and cover) fill in what is missing, apply it.
- **Save** (Ctrl+S) writes all applied changes to the files. A backup of every file is made first.

Only the table of contents and the metadata (and the cover image) are changed, never the book text. Reading positions and highlights in KOReader stay valid.

**More**
- [[status]] - what the coloured dots and the small pictograms mean
- [[tasten]]
- [[dateien]] - where settings, caches and backups are
- [[kosten]] - what is free, what costs money, what leaves the computer
- [[bereiche]] - one chapter per area
- [[einstellungen]] - every setting explained
- [[fehler]]
""")),
    ("ueberblick", "status", N_("Status and markers"), N_("""
The strip to the right of the book lists shows the status of each book:
- **red** ●: changed, not yet applied (**Apply all** in the library toolbar applies all of them: chapters, metadata, blurbs)
- **yellow** ●: applied, not yet saved
- **green** ●: saved (since opening)

Next to the dot small **pictograms** show what is missing or needs a look - each list only those that belong to its area. The **sidebar** shows the same pictograms per area, each with the number of books; a **double-click on a pictogram** opens the area with the matching filter (e.g. the wrench: Library, filter EPUB problems; the speech bubble: Metadata, filter No blurb).

- **Torn page** (red): the file cannot be read.
- **Question mark** (orange): questionable chapter names, not yet decided.
- **Light bulb** (blue): chapter suggestions waiting to be applied.
- **Hash sign #** (grey): entries that only have a number, no name was found (often fine for short books; can be ignored per book, [[status_ignorieren]]).
- **Speech bubble** (grey): no blurb.
- **Picture** (grey): no cover. **Small picture with corners** (orange): cover lower than the limit ([[einst_cover]]).
- **Not-equal sign** (orange): title, authors, series or number differ from Calibre.
- **Label with !** (orange): missing language or an invalid ISBN.
- **Wrench** (orange, Library only): problems in the EPUB file, mostly repairable ([[bibliothek_epub]]).
- **Two books with a dashed gap** (orange, sidebar and Book series only): series with missing numbers ([[reihen]]).
- **Floppy disk** (yellow, sidebar only): books with changes that are not saved yet.
- In Dictionary and E-reader: **book** (words looked up without result), **e-reader with !** (dictionaries missing or outdated), **tick** (connected).
- In Library and E-reader: **two arrows** (blue, books to sync with the e-reader) and **arrows against each other** (orange, changed on the computer and on the e-reader), see [[kobo_abgleich]].

Colours: red = error, orange = check it, grey = missing, blue = information, yellow = not saved. Hovering over the strip or a sidebar entry explains the markers. If the markers of an area do not fit into one line of the sidebar, they move to a second line below the name.

In the **library** dot and pictograms are in a column of their own, **Status**, always on the left: a right-click on a column header hides or shows it, its width can be dragged, a click on it sorts (unreadable files first, then the books with the most markers). The title bar shows an asterisk (*) after the version as long as something is not saved.

**Backgrounds**
- In the chapter table questionable rows are **red**; a click shows the reason in the status bar. **Yellowish**: only a number, no name found.

The strip can be switched off: Settings > General > Interface ([[einst_oberflaeche]]). Single pictograms can be hidden per place (sidebar, book lists, status column of the library): [[einst_marken]]. A pictogram of a single book that is not a problem can be ignored: [[status_ignorieren]].
""")),
    ("status", "status_ignorieren", N_("Ignoring problems"), N_("""
Not every pictogram is a real problem: a cover that is small on purpose, a book whose chapters simply have no names, an EPUB quirk without a fix, a series whose gap you will never fill. Those can be ignored.

- **Right-click** on books in the library, in the book lists of Table of contents and Metadata > **Ignore ▸** and the kind of problem (with several books selected: how many have it; **All of these** for everything shown). The pictogram disappears for these books - in the lists, the sidebar counts and the matching filters.
- In **Book series**: right-click a series > **Ignore gaps (…)**.
- Exactly this finding is ignored: if it changes (another cover that is small too, more questionable chapter names, other EPUB problems, a new gap), the pictogram comes back.
- **Stop ignoring ▸** in the same menu shows it again. The library filter **With ignored problems** lists all books with something ignored.
- What is ignored is kept in the settings folder (ignoriert.json), per book (by its Calibre ID, ISBN or title and author), so it also holds for the same book on the e-reader or in a copy.
""")),
    ("ueberblick", "tasten", N_("Keyboard shortcuts"), N_("""
**Everywhere**
- **Ctrl+O** open a folder, **F5** reload it
- **Ctrl+I** add books ([[bibliothek_hinzufuegen]])
- **Ctrl+S** save
- **Ctrl+Enter** apply (current book, or the dictionary form)
- **Ctrl+F** search field of the current area (Table of contents, Metadata, Book series, Dictionary), otherwise of the library; **Esc** in a search field empties it
- **Ctrl+B** collapse and expand the sidebar
- **Ctrl+1 … 9** choose an area in the order of the sidebar (9: KOReader)
- **F1** help for the current area; in the settings: help for the page shown

**Library**
- **Enter** or **double-click** opens the book (where: right-click menu, the bold entry), **Del** deletes the selected books after asking ([[bibliothek_loeschen]])

**Chapter table**
- **Double-click** or **F2** edits the new name, **Enter** confirms, **Esc** cancels, **Del** restores the original
- **Tab** / **Shift+Tab** (or **Alt+→** / **Alt+←**): level down / up

**Dialogs**
- **Enter** = OK, **Esc** = cancel; in the cover choice a **double-click** takes a cover at once
""")),
    ("ueberblick", "dateien", N_("Files and folders"), N_("""
**Settings folder** (Windows: %APPDATA%\\Bookbench, Linux: ~/.config/bookbench)
- **einstellungen.json**: all settings, including the API key (plain text).
- **tocfix_entscheidungen.json**: applied chapter names, so they are suggested again for other copies of the same book.
- **blurbs_cache.json**: looked-up blurbs and what was already tried without success.
- **vorschau/**: the KOReader profile of the KOReader area.
- **einlese-cache/**: what was read from the books, per library, so unchanged books open faster ([[einst_bibliothek]]).
Settings of older versions (next to the program or in a folder Kobo-Werkstatt, the old name) are copied over once. Settings > Advanced shows the paths and opens the folder ([[einst_erweitert]]).

**Backup folder** (default: Bookbench Backups in your user folder)
- Backups of the books before each save: <name>_YYYYMMDD_HHMMSS_<id>.epub.
- **KOReader/**: backups of the KOReader settings from the E-reader area.
- **Wörterbücher/**: dictionary files before they are built again.

**In the book folder**
- Nothing is created next to the books; the EPUB files themselves change when saving. A library on this computer ([[bibliothek_rechner]]) gets a hidden folder .bookbench with library.json (folder scheme, e-reader).

**On the e-reader**
- Only what you copy or restore yourself: KOReader settings (in the KOReader folder, e.g. .adds/koreader on a Kobo, [[kobo_geraete]]), dictionaries (data/dict in the KOReader folder), and the books when the e-reader folder is opened and saved.
""")),
    ("ueberblick", "kosten", N_("Costs and privacy"), N_("""
**Free, without a key**
- Google Books and Open Library: blurbs ([[klappentexte_nachschlagen]]) and covers ([[cover_aendern]]). Sent: ISBN, title and author of the book. Google Books without a key shares one daily quota with everyone else; an own key (also free) gives you your own ([[einst_online]]).
- Everything else in the program runs on the computer only, apart from the update check (GitHub, can be switched off: [[einst_updates]]), building a dictionary from a wiki (the wiki you enter) and, when you agree, installing a missing package (pypi.org). No telemetry.

**Costs money: Claude (Anthropic API)**
- Blurbs that the free sources do not have: about 1 to 2 cents per book, with web search about 1 cent more.
- Dictionary: summarizing wiki articles, cross-checking, filling gaps with Claude: from a few cents per entry; before larger jobs the estimated cost is asked.
- You need your own API key (console.anthropic.com), billed by Anthropic. Without a key nothing goes to Claude.
- Sent: title, author, series and language of the book, the profile's instructions; for the dictionary the term, topic and article text. **Book text never leaves the computer** - searching the books for names happens locally.

**Avoiding costs**
- Results are kept in the cache; looking up again costs nothing ([[dateien]]).
- From Calibre costs nothing and is used first.
- Look up all only asks Claude for books the free sources do not know, and asks before it starts.
""")),
    ("", "bereiche", N_("Areas"), N_("""
The sidebar on the left switches between the areas (Ctrl+1 … 9):
- [[bibliothek]] - all books in a table
- [[kapitel]] - table of contents: chapter names and levels
- [[metadaten]] - title, authors, series, publisher, language, ISBN, tags, own fields, blurb and cover
- [[reihen]] - all series with their books, missing numbers and reading state
- [[sammlungen]] - KOReader's collections: own lists of books in your own order
- [[statistik]] - reading time, pages, finished books and pace per month and year
- [[woerterbuch]] - your own dictionaries
- [[kobo]] - the connected e-reader: backups, dictionaries, ejecting
- [[vorschau]] - a book in the desktop KOReader
- [[erweiterungen]] - patches and plugins from GitHub: source, updates (below KOReader)

The toolbar has two rows: at the top always the same buttons - Open, Reload and Save on the left (greyed out in Dictionary, E-reader and KOReader, which save by themselves), Help on the right -, below them the buttons of the current area. [[speichern]] applies to all book areas together. The **Edit** menu only holds the commands of the area shown; Dictionary, E-reader and KOReader have menus of their own, shown in their area. **View** holds the theme, the sidebar switch and, in the library, the columns.

**Hiding entries**: right-click an area or a subpage in the sidebar > **Hide**. Right-click anywhere in the sidebar > **Show again** (or **Show all**) brings it back. The library cannot be hidden. A hidden area keeps working - it can still be opened from menus or a double-click - only its line and its pictograms are gone from the sidebar.

The **book lists** on the left of Table of contents and Metadata (and the list of the dictionary; in the KOReader area the left column) can be made wider or narrower by dragging the divider to their right; the width is remembered, a double-click on the divider restores the default. A name that does not fit is shown completely in a tooltip when the mouse is over it, together with what its pictograms mean.
""")),
    ("bereiche", "suche_filter", N_("Search and filters in the lists"), N_("""
Above the book lists of **Table of contents** and **Metadata** there is a search field and a filter (the KOReader area has a book selection instead of a list). Each list has its own; they do not affect each other or the library.

- **Search** finds parts of the title, series or author, case does not matter. **×** in the field empties the search, **Esc** search and filter.
- When a filter is active, the line above says how many books are shown: "Books: 3 of 12".
- The book you are working on stays selected as long as it fits. If it no longer fits, the next fitting book below is selected (otherwise the one above).
- **Apply** alone does not refill the list, so the book does not vanish while you work on it. Only changing search or filter, **Reload** or **Apply all** takes it out.
- If a hidden book is opened from elsewhere (double-click in the library), search and filter of that list are reset.
- Ctrl+F jumps to the search field of the current area.

**Filters**
- **Table of contents**: With suggestions, Questionable names (⚠, not yet decided), Some without names (single entries only with a number), Changed chapters (applied or edited, not yet saved).
- **Metadata**: Changed, No blurb, Blurb only in Calibre, Differs from Calibre, No author sort, No language, No ISBN, Edited in KOReader, No cover, Small cover (below the limit in [[einst_cover]]).

Search and filters are not remembered; after a restart all books are shown again.
""")),
    ("bereiche", "bibliothek", N_("Library"), N_("""
All books of the opened folder (with all subfolders) with series, number, author, state of the chapters, blurb and cover.

- A click on a column header sorts (▲ ascending, ▼ descending), a second click reverses. Moving, hiding and widths of the columns: [[bibliothek_spalten]].
- **Search** filters by title, series and author; the **filter** shows only changed books, unreadable files or books whose series is not in the EPUB. Filters by chapters, blurbs and covers are above the lists of those areas ([[suche_filter]]).
- **Double-click** opens the book in the Table of contents area; under Settings > General > Interface it can be Metadata, the KOReader area or the KOReader window instead ([[einst_oberflaeche]]).
- **Right-click** on a book: open it in Table of contents, Metadata, the KOReader area or start it in the KOReader window. The entry marked "Double-click" is the one the double-click uses. **Show series** jumps to the book in [[reihen]]; **Move to series …** and **Add to collection** work on all selected books ([[reihen]], [[sammlungen]]).
- **Several books**: Ctrl+click and Shift+click select more than one; right-click > **Edit metadata of n books** takes them to the Metadata area for editing together ([[metadaten_mehrere]]), **Remove advert text from n books** and **Check EPUB files of n books** work on just those; **Look up metadata …** opens the look-up window for the selected books ([[metadaten_nachschlagen]]).
- **New books**: File > Add books (Ctrl+I) or drag them onto the window ([[bibliothek_hinzufuegen]]); a library on this computer instead of the e-reader: [[bibliothek_rechner]].
- **Advert lines** like OceanofPDF.com: Edit > Remove advert text … ([[bibliothek_cleaner]]).
- **Duplicates**: Edit > Find duplicates … ([[bibliothek_duplikate]]).
- **Renaming by folder scheme** (library on this computer or e-reader): Edit > Rename by folder scheme …, or right-click on books ([[bibliothek_umbenennen]]).
- **Broken EPUB files**: Edit > Check EPUB files … ([[bibliothek_epub]]).

**Columns**
- **Chapters**: **suggestions** (the book text has chapter names the table of contents lacks), **without names** (only numbers, nothing in the text either), **no names found** (only a few matches - probably coincidence, so nothing is suggested), **ok**, **ok (2 without names)** (almost all have names, single ones only a number, e.g. a prologue).
- **Blurb**: where it comes from (Google Books, Calibre, a website), "yes" if unknown, "in Calibre" if only Calibre has one, "changed".
- **Cover**: size of the title image in pixels, "changed" for a new one not yet saved.
- **Series**: from the EPUB; if it is only in Calibre or KOReader's data, the status bar says where from ([[bibliothek_calibre]]).
- **Publisher**, **Language**, **ISBN**, **Published**: hidden at first; show them with a right-click on a header or View > Library columns.
- **Own fields** (Settings > Metadata and Calibre, e.g. a subtitle #subtitle): one column each with your label, hidden at first, at the end of the column menu.
- **Read status**, **Last read**, **Reading time**: what KOReader knows about your reading - unread, 53 %, finished, on hold ([[bibliothek_lesestand]]). Last read and Reading time are hidden at first.
- **Status** (left): the coloured dot and the pictograms of each book ([[status]]).

**Filters** All books, Changed (anything not yet saved, or saved since opening), Unreadable files, EPUB problems ([[bibliothek_epub]]), No series in the EPUB, With ignored problems ([[status_ignorieren]]); Unread, Currently reading, Finished, On hold from KOReader's reading state ([[bibliothek_lesestand]]).

**Info panel** next to the table: [[bibliothek_infopanel]].

**Deleting** books: [[bibliothek_loeschen]].
""")),
    ("bibliothek", "bibliothek_hinzufuegen", N_("Adding books"), N_("""
File > **Add books …** (Ctrl+I) opens a window for new books. Put EPUB, KEPUB, PDF or Kindle files (AZW3, AZW, MOBI) in with **Add files …**, **Add folder …** (with all subfolders) or simply drag them onto the window or the main window.

**The list**
- One row per file with title, author, series, number and where it will go (**→** path in the library, following the folder scheme, [[bibliothek_ordnerschema]]).
- **Action** per book: Add, Skip, Replace existing, Keep both. Several rows at once: select them and use **Set action for selected …**.
- **⧉ Possible duplicate**: the library already has the book, recognised in this order by the Calibre ID, the ISBN, or title and first author (ignoring case, punctuation and a leading "The"). Calibre ID and ISBN only count if the titles are similar too: some publishers give many books the same one. Duplicates are set to Skip; you decide - **Add** (also for the selection) keeps both. Changing title, authors or ISBN in the form checks again: if the book is no longer a duplicate, it is set to Add.
- **Replace existing** overwrites the existing file **at its path**, so KOReader keeps the reading position and highlights (they are stored next to the file name). A backup is made first ([[speichern]]). Not offered when the formats differ (a PDF for an EPUB): keep both, then delete the old one if you like. A PDF that replaces a PDF keeps the series and other data of the old one, unless it brings its own.
- **Keep both** adds the new copy next to it; if the path is taken, " (2)" is added to the name.
- Unreadable files are shown with ⚠ and skipped.

**Checking metadata**
On the right: title, authors, author sort, series, number and ISBN of the selected book. Changes go into the copy in the library, the original file stays as it is; the target path follows at once. Everything else (blurb, cover, own fields) afterwards in the Metadata area.

**Add n books** copies the books, then the library is read again (only the new books really, thanks to the reading cache, [[einst_bibliothek]]) and the first new book is selected. Unsaved changes in the library must be saved or discarded first.

Bookbench does not convert to KEPUB: EPUB is fine for KOReader, existing KEPUB files are taken as they are.

**Kindle books** (AZW3, AZW, MOBI, since 3.3) are converted to EPUB right when they are put into the list; the row then says **(from AZW3)** and so on. Newer Kindle books (KF8: AZW3 and most MOBI/AZW files since 2011) become an EPUB with their formatting, table of contents and cover. Old MOBI files only carry simple formatting; Bookbench splits them into chapter files at their page breaks. Kindle files have no series, so set it in the check list. The **original** is kept in the folder **Originale** of the library, under the same path as the EPUB with its own extension - not in the book list, not on the e-reader; deleting, restoring or renaming the book takes it along. The folder can be changed in Settings > Library and import ([[einst_bibliothek]]). **Not converted**: books with DRM, Topaz and KFX books - the row says why. PDF files are taken as they are ([[bibliothek_pdf]]).
""")),
    ("bibliothek", "bibliothek_ordnerschema", N_("Folder scheme"), N_("""
The folder scheme says where a new book goes inside the library, e.g. **{author_sort}/[{series}/][{series_index:2} - ]{title}** gives "Abnett, Dan/The Horus Heresy/01 - Horus Rising.epub", and for a book without a series "Abnett, Dan/Ravenor.epub".

- Placeholders like in Calibre: {title}, {authors}, {author} (first author), {author_sort}, {series}, {series_index}, {publisher}, {language}, {isbn}.
- **{series_index:2}** fills up to two digits with zeros (3 → 03; 1.5 stays 1.5).
- **[…]**: the part in square brackets is left out when a placeholder in it is empty.
- Characters that Windows or the e-reader do not allow (: ? * " < > | \\ /) become _.

**Where the scheme comes from**
1. Saved for this library (Settings > Books > Library and import, [[einst_bibliothek]]).
2. Otherwise detected from the books: Bookbench puts the metadata of every book into its path and looks for the scheme most books follow. It is used if at least half of the books match, and saved with the first books added.
3. Otherwise the default from the settings.

Existing books are never moved or renamed - not even when the scheme changes.
""")),
    ("bibliothek", "bibliothek_rechner", N_("Library on this computer"), N_("""
The main copy of the books can live in a folder on this computer, like in Calibre, and the e-reader gets them from there. Editing directly on the e-reader keeps working as before.

**New library from e-reader** (File menu): copies all books of the connected e-reader into a folder on this computer, with the same folder structure. KOReader's .sdr folders (reading positions, highlights) stay on the e-reader. Calibre's metadata.calibre is copied along, so series and blurbs that are only in Calibre are still found ([[bibliothek_calibre]]). Book information edited in KOReader itself (series, title, authors … in custom_metadata.lua) is written into the copies, so the library does not lose it; the sync then offers to write it into the files on the e-reader too. The folder scheme is detected from the books ([[bibliothek_ordnerschema]]) and the new library is opened. Running it again into the same folder only copies what is missing. Books that are different there are never overwritten; the sync shows them, and you choose the side.

**.bookbench folder**: the library folder gets a hidden folder .bookbench with library.json (folder scheme, which e-reader belongs to it). It lies in the library folder on purpose: if the folder moves or is synced between Windows and Linux, this comes along.

New or changed books get to the e-reader (and back) with the sync in the E-reader area ([[kobo_abgleich]]).

Books that lie elsewhere than the folder scheme says can be moved to their place with **Edit > Rename by folder scheme …** ([[bibliothek_umbenennen]]).
""")),
    ("bibliothek", "bibliothek_umbenennen", N_("Renaming by folder scheme"), N_("""
Moves the books of a **library on this computer** ([[bibliothek_rechner]]) or of an **e-reader** to where the folder scheme puts them ([[bibliothek_ordnerschema]]) - after you corrected authors, series or numbers, or to file books Calibre or the e-reader put somewhere else. Not in a loose folder.

**Starting**: **Edit > Rename by folder scheme …** (Library area) for all books, or **right-click** on selected books in the library > Rename … by folder scheme.

**The window**
- **Folder scheme**: the library's scheme; you can change it here, e.g. to try another one. **Library's scheme** goes back to the saved one; **Save as the library's folder scheme** keeps the changed scheme for this library (new books are filed by it too). On an e-reader: the scheme of the library it belongs to, otherwise the one Bookbench detects from the books (or the default, like when adding books); **Usual scheme** goes back to it.
- **All books** or **Selected books**.
- The list shows every book that would move, with its path now and the new one; everything is checked, untick what should stay. Books that already lie right are not listed.
- **name taken - gets a number**: another file already has that name; the book gets " (2)" (" (3)" …) like when adding books.
- In grey, not renamed: books with **unsaved changes** (the new name would depend on them; save first), unreadable files, books for which the scheme gives no name.
- While any book has unsaved changes, renaming is not possible: the library is read in again afterwards and the changes would be lost. Save or discard them first.

**What happens**
- Only the files move, their content stays exactly as it is. Two books can swap names; a change of upper/lower case only works on Windows too.
- KOReader's data folder (.sdr) next to a book moves with it (if the library has any).
- **Collections** ([[sammlungen]]) and the **remembered reading state** ([[bibliothek_lesestand]]) follow the books.
- Folders that become empty are removed.
- Before that, library.json and the sync state (.bookbench/abgleich.json) are copied to the backup folder.

**Undo**: **Edit > Undo last renaming …** moves the books of the last run back - as far as they still lie at their new place and the old place is free. Only the last run can be undone, and only once.

**On the e-reader**: KOReader keeps a book's data and several lists by its path. When you rename books on the e-reader (directly, or through the sync), Bookbench moves along:
- the book's data folder (.sdr: reading position, highlights, notes), also when KOReader keeps it in its central docsettings folder
- the history and the last opened book (Bookshelf's top card)
- collections, including stories in anthologies
- Bookshelf's Hardcover links and its "finished on" dates, and the cover cache (so covers need not be made again)
Each KOReader file is backed up before it changes; if the backup fails, that file is left unchanged and reported. A book, its .sdr folder and the original of a converted Kindle book move together: if one of them cannot be moved, all go back to the old place and the book is reported (if even that fails, the message says where the parts are). That includes books that already took its place when names are swapped; nothing is ever overwritten. The reading statistics and the hash-based book data do not depend on the path. Eject the e-reader properly afterwards; KOReader reads the changes when it starts.

**Library and e-reader together**: renamed on the computer, the sync in the E-reader area shows such books as **renamed on the computer** ([[kobo_abgleich]]) and offers **Rename on the e-reader** (checked) - instead of deleting the old file and copying a "new" one, which would leave KOReader's reading data behind. Renamed on the e-reader, the sync offers **Rename on the computer**.
""")),
    ("bibliothek", "bibliothek_loeschen", N_("Deleting books"), N_("""
**Delete …** (right-click on books in the library, **Del**, or Edit > Delete selected books …) asks once more and then moves the books out of the opened folder - on the computer as well as on the e-reader.

- Nothing is deleted for good: the files and KOReader's book data next to them (the .sdr folder: reading position, highlights, notes) go to the backup folder, subfolder **Gelöschte Bücher** with date and time, keeping their folders. Empty folders left behind disappear. On the e-reader this frees the space.
- **Edit > Undo last deletion …** puts the books of the last deletion back where they were, as long as nothing else lies there. If a sync deleted books on the computer and on the e-reader, both sides come back. Older deletions stay in the backup folder; copy them back by hand or with Add books ([[bibliothek_hinzufuegen]]).
- Unsaved changes have to be saved or discarded first, because the library is read in again afterwards.
- KOReader's history and collections keep their entries; KOReader shows a missing book there as deleted or leaves it out, and after undoing it is all back. In a library on this computer the sync afterwards offers to delete the book on the e-reader as well (not preselected, [[kobo_abgleich]]).
""")),
    ("bibliothek", "bibliothek_cleaner", N_("Removing advert text"), N_("""
Some books carry lines like "OceanofPDF.com" at the end of each chapter. **Edit > Remove advert text …** (in the Library area) searches all books for them, **right-click a book in the library > Remove advert text …** only that book.

**The window**
- One entry per book with its places, each with the text around it: …before ⟦found⟧ after….
- **Removes**: *whole <div>* (or p, a …) - the text stands in a container of its own, the container goes too, so no empty line stays behind. *Text only* - the text stands in a paragraph with other content, only the text goes.
- Everything is checked; untick places or whole books you want to keep.
- **Remove n places** writes the books right away (a backup is made first, [[speichern]]) and reads them again. Books with unsaved changes are skipped; save or discard first, then **Search again**.
- **Patterns …** opens the settings ([[einst_cleaner]]).

A **link** whose address matches counts too, however it is labelled: it is shown as label → address (e.g. "Download more books → https://oceanofpdf.com") and removed as a whole. Matches in other attributes (an image file name, a class) do not count.

Text in the head of a file (e.g. the title of a chapter file) is not touched. KOReader may shift a bookmark or the reading position in the same chapter by a line.
""")),
    ("bibliothek", "bibliothek_epub", N_("Checking EPUB files"), N_("""
Bookbench checks every book when it reads the library and marks problems with a **wrench** in the library and the sidebar ([[status]]); hovering over it lists them. **Edit > Check EPUB files …** opens the window for the marked books (if none is marked: all), **right-click a book > Check EPUB …** for the selected ones.

Checked is what disturbs reading or trips up KOReader, the Kobo software, Calibre and other tools - not a complete epubcheck:
- **mimetype file** missing, not the first file in the archive, compressed or with the wrong content - repaired by writing the file anew.
- **Manifest**: an entry without its file (removed, also from the reading order), a file without an entry (added), a duplicate ID (the later one renamed).
- **Reading order** (spine) with an unknown entry: removed.
- **Cover** not declared, although the book has a title image: declared, as KOReader and the Kobo software expect it (meta cover, with EPUB 3 also cover-image).
- **Broken reference**: an image or stylesheet that is not there - the reference is removed; a link to a missing file - the link is undone, its text stays.
- **Link to a missing place** (#anchor): it then jumps to the start of the file.
- **Table of contents**: an entry pointing to a missing place now points to the file; one pointing to a missing file is only reported (Table of contents area: [[kapitel]]).
- **Duplicate ID** in one file: the later one is renamed (links keep going to the first).
- **Not valid XML**: only reported - KOReader usually reads such files anyway. Named entities like &nbsp; are not counted.

**The window** lists the findings per book with what the repair does; repairable ones are checked, untick what should stay. **Repair n problems** writes the books right away (a backup is made first, [[speichern]]), reads them again and checks once more. Only the affected places change, everything else in the files stays byte for byte. Books with unsaved changes are skipped.
""")),
    ("bibliothek", "bibliothek_pdf", N_("PDF books"), N_("""
Bookbench also reads **PDF** books (since 3.3). A PDF has no editable table of contents, so it does not appear in the Table of contents area, and removing advert text and the EPUB check only work with EPUBs. Everything else works as with an EPUB: metadata, series, blurb, own fields, cover, the info panel.

**Where the information goes** - what a PDF has a place for is written into the PDF itself, the rest next to it:
- **In the PDF**: title, authors, blurb (as the subject - that is where KOReader reads the description of a PDF), tags (keywords), language, publication date and publisher - in the document information and in the XMP metadata that other programs read. Only what changed is written, as an incremental update: the old content stays byte for byte and new data is appended. A backup is made first ([[speichern]]).
- **Next to it** in KOReader's book data folder <Name>.sdr, in **custom_metadata.lua** - the file KOReader itself writes when you edit book information on the e-reader: **series and number** there as KOReader's own fields, so KOReader shows them like with an EPUB; everything else (number to, ISBN, author sort, the source of the blurb, own fields such as a subtitle) in a section of its own. What you changed in KOReader itself stays and is shown as **← KOReader: …** ([[metadaten]]).
- **Cover**: without a cover of its own, page 1 is the cover. A new cover is stored as cover.jpg (or .png) in the .sdr folder - KOReader's "custom cover".

Bookbench reads the series Calibre wrote into a PDF (XMP) the first time it sees the book. **Encrypted PDFs** (with an empty user password) can be read; Bookbench does not change the PDF itself then, only what goes next to it.

Renaming and deleting take the .sdr folder along. An EPUB and a PDF of the same name in one folder share it: then only the files of the one you rename or delete go with it, the reading state of the other stays. **Adding** PDFs ([[bibliothek_hinzufuegen]]), **New library from e-reader** and the **sync** with the e-reader ([[kobo_abgleich]]) take a PDF's book data along: custom_metadata.lua and its own cover belong to the book, so a series changed in Bookbench reaches KOReader and one changed in KOReader reaches the library ("changed on the e-reader"). The rest of the .sdr folder - reading position, highlights, notes - stays where it is, as with an EPUB.
""")),
    ("bibliothek", "bibliothek_duplikate", N_("Finding duplicates"), N_("""
**Edit > Find duplicates …** (in the library) looks for the same book more than once in the opened folder. Two books count as the same if they have the same **Calibre ID** or the same **ISBN** (both only with a similar title), the same **title and first author** (articles, punctuation and upper/lower case do not matter) or the same **file content** (a copy under another name). Books linked that way form one group - an EPUB and a KEPUB of the same book, and a copy of one of them, end up together.

**Also compare file contents** reads every file that has exactly the size of another one; on the e-reader over USB that takes a moment. Without it, copies are only found by ID, ISBN or title.

Each group shows its copies with folder, format, size, date, read status, state of the chapters and cover, so you can choose which to keep. **Nothing is checked.** Check the copies to delete, then **Delete n copies …**: it asks first (and warns if all copies of a book are checked), backs up each file ([[speichern]]), and reads the library again. A book with unsaved changes cannot be checked. A double-click (or Show in Library) selects the copy in the library.

**Collections** ([[sammlungen]]) that contain a deleted copy get a kept copy of the same group instead (if any is left). KOReader's data next to a book (.sdr folder: reading position, highlights) is not deleted; in a library on the computer the next sync offers to delete the book on the e-reader too, not checked ([[kobo_abgleich]]).
""")),
    ("bibliothek", "bibliothek_lesestand", N_("Reading state from KOReader"), N_("""
Bookbench shows what KOReader knows about your reading. It only **reads** it and never writes anything back - mark a book as finished in KOReader itself.

**Where it comes from**
- **Status, progress, rating, highlights** from the book's data folder next to it (Book.sdr/metadata.epub.lua): KOReader writes "reading", "finished" or "on hold" (older KOReader: "abandoned") there, and how far you are. A book without such a folder was never opened: **unread**.
- **Reading time, pages read, last read** from KOReader's reading statistics (settings/statistics.sqlite3 in the KOReader folder of the e-reader), if the statistics plugin is on. Bookbench finds the book there by KOReader's own checksum, otherwise by title and first author.

**When it is read**
- **Folder on the e-reader** opened (or the e-reader itself): fresh on every reading-in (F5).
- **Library on this computer** linked with the e-reader ([[kobo_abgleich]]): when the e-reader is connected, Bookbench reads the state of all books there and notes it in the library's library.json. Without the e-reader you see that note; the library header says from when (the tooltip names the e-reader). Books that were not on the e-reader count as unread.
- Other folders: only if .sdr folders lie next to the books (a copy of the e-reader), without statistics.

**Where you see it**
- Library: columns **Read status** (unread, 53 %, finished, on hold), **Last read** and **Reading time** (the last two hidden at first: right-click on a header), sortable; filters **Unread**, **Currently reading**, **Finished**, **On hold**.
- Status bar when a book is selected, and the line above the form in the Metadata area: finished on …, last read, reading time, pages read, rating stars, highlights.
- [[statistik]]: the history over time - reading time, pages and finished books per month and year, pace.
""")),
    ("bibliothek", "bibliothek_infopanel", N_("Info panel"), N_("""
The **info panel** right of the table shows the selected book: cover, title, subtitle, author, series, reading state, status symbols and blurb - with your own layout.

- **On/off**: View > Info panel next to the library, or right-click on a column header > Info panel. The width is dragged at the divider (double-click on it: default width).
- **Templates**: with more than one template (Settings > Info panel) the list at the top of the panel switches between **Automatic** - the panel picks the template whose condition applies to the book, e.g. one of its own for a series - and a fixed template.
- **Several books** selected: the panel shows how many and offers **Edit together …** (the mass editing of the Metadata area, [[metadaten_mehrere]]).
- Click on the cover: show it large.
- **Bigger cover, more blurb**: is the cover the first block, it sits above a divider - drag it down and the cover grows (up to the width of the panel). Is the blurb the last block, it sits below a second divider and scrolls on its own. Both heights are kept; a double-click on a divider goes back to the height set in [[einst_infopanel]].
- **Editing**: **Edit** at the top right of the panel or a double-click on it turns the panel into a form, right where it is: one field for each field the text lines show (title, subtitle, authors, series and number …; reading state, file and the like are not editable). Typing works like in the Metadata area (red dot = being edited), **Apply** (Enter) applies, **Cancel** (Esc) goes back to the state before. Choosing another book closes the form, what you typed stays as a draft. **All metadata …** opens the book in the Metadata area (cover, blurb, looking up). Saved is with Ctrl+S as always.
- What it shows and how: Settings > Books > Library and import > Info panel ([[einst_infopanel]]) - quickest with the **gear** at the top right of the panel, also right-click on a column header > Info panel settings …
- It shows the current state, also changes not yet saved (e.g. a title changed in the Metadata area).
""")),
    ("bibliothek", "bibliothek_spalten", N_("Columns: sorting, moving, widths"), N_("""
**Sorting**
- A click on a column header sorts by it, a second click reverses. The arrow ▲ (ascending) or ▼ (descending) shows the column.
- Series sorts by series, then number, then title; No. by number; Cover by the height in pixels (no cover first); Status puts unreadable files first, then the books with the most markers.
- Right-click on a header: **Sort ascending** / **Sort descending** for this column.

**Moving columns**
- Drag a header sideways (hold the mouse button or touchpad): the column moves along and stays where you release it.
- Without dragging: right-click on the header > **Move "…" left** / **right**.

**Showing and hiding**
- Right-click on a header, or View > **Library columns**: one tick per column. A shown column comes back at its usual place. The last column cannot be hidden.
- **Status** is always the first column and cannot be moved; it can be hidden like the others.

**Widths**
- Drag the line between two headers. The widths stay exactly as drawn, also after resizing the window or a restart; no column stretches by itself. If the columns are wider than the window, a scroll bar appears below.
- As long as no width has been drawn, the columns are fitted to the window whenever its size changes.
- **Status** is as wide as the book with the most pictograms needs, unless you drag it.
- **Fit columns to the window** spreads the visible columns over the width, keeping their proportions.
- **Reset columns**: usual order, all columns, default widths fitted to the window.

Order, shown columns, widths and sorting are remembered in the settings.
""")),
    ("bibliothek", "bibliothek_calibre", N_("Calibre and series"), N_("""
**Series and blurbs from Calibre** (toolbar of the library) takes series, number and blurb from Calibre's **metadata.calibre**, but only where the EPUB has nothing - existing data is never overwritten. Then save as usual (Ctrl+S); after that the data is in the book itself, and KOReader, Bookshelf and the reading software of the e-reader see it without Calibre too.

**Where the file is**
Calibre writes metadata.calibre into the root folder of the e-reader when transferring books. It is searched for in the opened folder and in all folders above it; for a copy on the computer simply copy the file into the books folder too. Books are matched by path, file name, Calibre UUID or title and author.

**Where a series comes from**
- From the EPUB (Calibre or EPUB 3 notation).
- Only in metadata.calibre: shown, the status bar says so, the filter **No series in the EPUB** lists these books.
- Only in KOReader's own book data (metadata edited in KOReader, folder .sdr next to the book): shown too - this only works if the folder with the .sdr folders is opened, e.g. the e-reader directly.

In the Metadata area, **From Calibre** next to the blurb puts Calibre's description of a single book into the text field.
""")),
    ("bereiche", "kapitel", N_("Table of contents"), N_("""
The books on the left, the table of contents on the right: **Entry** (as in the book), **New** (suggestion or own name), **Note**. Below are the first lines of book text at the selected entry.

The table of contents is a tree: sub-entries are indented below their parent, the small arrow in front folds them in and out.

**Names**
- **Double-click** on a row (or F2) edits the new name. Leave it empty or press **Del** = original.
- **Apply** (Ctrl+Enter) applies what is in the New column - including the unchanged suggestions.
- **Apply all** applies the suggestions of all books that have no questionable entries. Books being edited (red dot: your changes, not applied yet) are applied too if you say yes to the question.
- **Suggestions** resets the book to the suggestions, **Original** to the unchanged table of contents (including the levels).

Where suggestions come from: the lines below a chapter number in the book text (how many: [[einst_kapitel]]).

**More**
- [[suche_filter]]
- [[kapitel_ebenen]]
- [[kapitel_fragwuerdig]]
""")),
    ("kapitel", "kapitel_ebenen", N_("Changing levels"), N_("""
- Select entries (several with Ctrl- or Shift-click), then **Tab** or **Alt+→** (or **Down** in the toolbar) moves them one level down, **Shift+Tab** or **Alt+←** (or **Up**) one level up.
- Sub-entries move along, as in Word's outline view.
- An entry can be at most one level deeper than the one above; the first one is always at the top. What is not possible is said in the status bar.
- Column Note: "Level 2 → 3". Apply and save as with the names.
- When saving, the nesting in nav.xhtml and toc.ncx is rebuilt; the entries themselves (links, names, IDs) stay unchanged, reading positions in KOReader stay valid. Bookends (%chap_title_1 etc.) follows it.
- If nav.xhtml and toc.ncx have a different number of entries, the levels of this book cannot be changed; the status bar gives the reason.
""")),
    ("kapitel", "kapitel_fragwuerdig", N_("Questionable names and decisions"), N_("""
**Questionable** (red background, ⚠ in the list) are:
- the same name several times in the book,
- very short or very long names,
- chapters without names between chapters with names,
- books with only a few matches.
A click on the row shows the reason in the status bar. Apply the name, change it or put the original back - after applying, the entry no longer counts as questionable.

**Yellowish** rows have only a number and nothing was found in the text; a double-click lets you enter your own name.

**Decisions**
Applied names are remembered in **tocfix_entscheidungen.json** in the settings folder ([[dateien]]). If the same book turns up again (another copy, after a new transfer from Calibre), these names are suggested at once.
""")),
    ("bereiche", "metadaten", N_("Metadata"), N_("""
The books on the left, in the middle a form with the metadata stored in the book: **title**, **authors**, **author sort**, **series** and **number**, **publisher**, **published**, **language**, **ISBN** and **tags**, followed by your **own fields** from Calibre columns ([[metadaten_felder]]). Below the form the **blurb** ([[klappentexte]]), on the right the **cover** ([[cover]]).

Several books at once: select them with Ctrl+click or Shift+click in the list ([[metadaten_mehrere]]).

- Type in the fields; the book turns red (changed, not applied). **Apply** (Ctrl+Enter or Enter in a field) applies form and blurb and makes the book yellow, **Save** (Ctrl+S) writes it into the file, with backup. **Apply all** (toolbar) applies metadata and blurbs of every red book at once, after a question.
- **Discard** restores values, blurb and cover from the file. This also drops a series taken over with **Series and blurbs from Calibre** in the library.
- Several authors are separated with **&**, as in Calibre: "Dan Abnett & Graham McNeill". The **author sort** works the same way ("Abnett, Dan & McNeill, Graham"); with as many names as authors each author gets his own, otherwise the first one gets the whole text.
- **Number** sits behind the series and only takes numbers; the arrows (or arrow up/down, mouse wheel) count up and down; on an empty field the up arrow starts at the next number of the series (after the highest of the other books). Without a series the field is greyed out. It may have decimals, e.g. 1.5 or 0.9 for a story between two books; a comma is turned into a point, as in Calibre.
- **to** behind the number is only for a **collection** (omnibus): an omnibus of books 1 to 3 gets number 1 and to 3; leave it empty for a single book. Calibre and KOReader only know one number, so they see 1 and sort the omnibus where book 1 would be. Bookbench keeps the last number in the book itself (an extra entry Calibre and KOReader leave alone), shows "1–3" in the library and counts 2 and 3 as present in [[reihen]]. **Number series** keeps the range: after an omnibus 1–3 the next book gets 4.
- **Tags** are separated with commas.
- **Suggestions:** authors, series, publisher, language, tags and own text fields suggest values from the other books while you type; **arrow down** in an empty field shows all. With several authors or tags the suggestion is for the part after the last & or comma.
- **Language** as a code, e.g. en, de or en-GB. KOReader uses it for hyphenation.
- **Published** is the publication date (dc:date in the book, where Calibre and KOReader read it): 2015, 2015-03 or 2015-03-01; 1.3.2015 or 3.2015 are turned into that form when applying. A year and a full date of the same year count as equal when comparing with Calibre. Can be switched off in [[einst_metadaten]].
- Below the form Bookbench warns about an invalid ISBN, an impossible date, a missing language or title, a number without series and values that do not fit an own field (e.g. letters in a number column).
- If Calibre or KOReader have a different value, it is shown behind the field (below it when there is not enough room): **← Calibre: …**. A click on ← puts it into the field ([[metadaten_calibre]]). This needs Calibre's metadata.calibre next to the books; without it there is nothing to compare, and the one-time import ([[calibre_import]]) is the way to take Calibre's values.

The cover panel on the right can be made wider or narrower with the divider between form and cover; the width is remembered, a double-click on the divider restores the default.

The file name is never changed: KOReader keeps reading positions and highlights in a folder named after the file (.sdr), they would be lost.

After saving, KOReader only shows the new values after re-reading the book information (Cover browser > Extract and cache book information).

**Toolbar**: Apply, Discard, **Look up …** ([[metadaten_nachschlagen]]), From Calibre (only with the Calibre comparison on), **Complete ▾** for all books: look up all missing blurbs, look up all missing covers, import from a Calibre library ([[calibre_import]]), fill metadata gaps from Calibre; **Several books ▾** for the selected books ([[metadaten_mehrere]]).

**Markers** in the list show what a book lacks: speech bubble (blurb), picture (cover), not-equal sign (Calibre), label (language/ISBN) - see [[status]].

**More**
- [[metadaten_nachschlagen]] - looking up metadata, blurb and cover
- [[metadaten_mehrere]] - editing several books at once
- [[metadaten_calibre]] - comparing with Calibre and KOReader
- [[calibre_import]] - taking Calibre's data over once
- [[metadaten_felder]]
- [[klappentexte]]
- [[cover]]
- [[suche_filter]]
""")),
    ("metadaten", "metadaten_nachschlagen", N_("Looking up metadata"), N_("""
**Look up …** in the toolbar of the Metadata area (also Edit > Look up metadata … and right-click in the library) asks Google Books, Open Library and Apple Books (title, authors, date, blurb, a large cover; no ISBN or publisher) for the selected book and shows what they know, like Calibre's "Download metadata". Free; an own Google Books key avoids the shared quota ([[einst_online]]).

**Search**
- Title, author and ISBN come from the book and can be changed; Enter or **Search** searches again.
- **Language**: "Same as the book" (or the preferred language from [[einst_klappentexte]]). Another language searches without the ISBN - an ISBN belongs to exactly one edition, the one of your book - and only finds editions in that language. Their title may be a translation: type it into the title field if nothing turns up.

**Hits** (left) with a small cover, title, author, publisher, date, language and source. Open Library often has several editions under one work; its hits come without ISBN for that reason.

**Comparison** (right): one row per field - Now (the book) and Hit - plus subtitle (if you have an own field like #subtitle, [[metadaten_felder]]), blurb (whole text as tooltip) and cover (both images).
- Ticked at first are only fields the book does not have. Values the book already has are only replaced if you tick them; equal values show (=) and cannot be ticked.
- A click on a row ticks or unticks it. **Open the hit's page** shows the source in the browser.
- Tags from Google Books are its categories ("Fiction / Science Fiction" becomes Fiction, Science Fiction).

**Apply** puts the ticked values into the book like the form does (yellow), the blurb as applied and the cover through the cover panel (format and size as set in [[einst_cover]]). **Save** (Ctrl+S) writes them with backup.

**Several books** selected ([[metadaten_mehrere]]): the window goes through them one after another - **Apply and next** (Ctrl+Enter) or **Skip**. After the last book it closes; the status bar says how many were changed.
""")),
    ("metadaten", "metadaten_mehrere", N_("Several books at once"), N_("""
Select several books in the list on the left: **Ctrl+click** adds or removes a book, **Shift+click** selects a range, **Ctrl+A** (or Several books ▾ > Select all books in the list) selects everything the search and filter show. In the library, select books the same way and right-click > **Edit metadata of n books**.

**The form with several books**
- A field shows the value all selected books share. Where they differ it stays empty with **(various)** in grey.
- Only fields you **type into** count; their label turns red. A field you empty is cleared in all books. Fields you do not touch keep each book's own value - so you can set the publisher of 20 books without touching their titles.
- **Authors**, **tags** and own list fields have a choice behind them: **Replace** (the field gets exactly what you typed), **Add** (your values are added, nothing twice) or **Remove** (your values are taken out, upper/lower case does not matter). Separate several values with & (authors) or a comma (tags).
- **Apply** (Ctrl+Enter) first shows a **preview**: every book with the fields that change, before and after, and warnings (e.g. an impossible date). Apply there puts the values into the books like the form (yellow); **Save** (Ctrl+S) writes them, with a backup of each file.
- **Discard** asks, then restores metadata, blurb and cover of all selected books that have changes.
- Blurb and cover stay empty while several books are selected; they are edited one book at a time.

**Several books ▾** (toolbar)
- **Look up blurbs …**: goes through the selected books one after another in the window for choosing a blurb ([[klappentexte_vergleichen]]).
- **Number series …**: numbers the selected books in the order of the list, from a start value with a step (0.5 gives 1, 1.5, 2 …). Optionally gives them all the same series; empty keeps each book's series. Sort or filter the list first if the order is not right.
- **Search and replace …**: in one field of the selected books (with one book selected: only that one). Without **regular expression** the text is taken literally; with it, \\1 in the replacement inserts the first group. **Match case** is off by default. The window counts the books with a match.
- **Author sort from authors**: sets the author sort the way Calibre does by default ("Dan Abnett & Nick Kyme" → "Abnett, Dan & Kyme, Nick").
- Number series, search and replace and author sort show the preview first, like Apply.
""")),
    ("metadaten", "metadaten_calibre", N_("Calibre and KOReader"), N_("""
**Calibre**
If Calibre's **metadata.calibre** is found ([[bibliothek_calibre]]) and the comparison is on ([[einst_metadaten]]), Calibre's value is shown next to (or below) every field where it differs: **← Calibre: …**. A click on **←** puts the value into the field. Matching values are not shown.

- **From Calibre** (toolbar) puts all differing values of this book into the form - check them, then apply.
- **Complete ▾ > Fill metadata gaps from Calibre** (also in the Edit menu of the library) works on all books, but only on fields that are empty in the book. It applies directly (yellow); save afterwards.
- A **not-equal sign** in the list means title, authors, series or number differ from Calibre. The filter **Differs from Calibre** also counts the other fields.
- Calibre stores languages as three letters (eng); Bookbench compares them with the two-letter codes of the book (en) and takes over the short form.

**Important:** When Calibre sends a book to the e-reader again, it writes its own values into the file. Change the metadata in Calibre as well, otherwise your changes in Bookbench are overwritten. If you no longer use Calibre, switch the comparison off: [[einst_metadaten]].

**KOReader**
If you edited the book information in KOReader itself (Book information > long-press a field), KOReader keeps it in **custom_metadata.lua** in the .sdr folder next to the book and shows it **instead of** the values in the file. Bookbench shows these values next to the fields as **← KOReader: …** (only when the folder with the .sdr folders is opened, e.g. the e-reader directly) and points it out below the form. The filter **Edited in KOReader** lists these books. To make KOReader show the file again, reset the fields in KOReader.
""")),
    ("metadaten", "metadaten_felder", N_("Own fields"), N_("""
In Calibre you can add columns of your own (Preferences > Add your own columns), e.g. a subtitle with the lookup name **#subtitle**. Bookbench shows such columns as further fields below the usual ones - which ones and with what label, you decide in [[einst_metadaten]]. The label is yours and is not translated: a column named "Untertitel" in Calibre stays "Untertitel" in the English interface until you rename it there. **From Calibre** there adds all columns found in metadata.calibre at once.

- Bookbench reads and writes the columns the way Calibre stores them in the book: in EPUB 2 one entry per column, in EPUB 3 all own columns together in one entry. Columns you do not show stay untouched.
- If the book does not have a column yet, Bookbench takes its definition (type, how values are separated) from metadata.calibre, so Calibre recognises it when adding the book again. Without metadata.calibre a plain text column is written.
- Columns with several values ("Ampersand separated text", "Comma separated text") are shown joined with " & " or ", ". Careful: a text containing **&** is then split into two values, just like in Calibre.
- Number columns (whole numbers, decimals, rating) only take numbers, yes/no columns yes or no; dates are shown without time.
- KOReader only knows title, authors, series, language, tags and description; own fields are for Calibre and for you.
""")),
    ("metadaten", "calibre_import", N_("Import from Calibre"), N_("""
If you want to stop using Calibre, take its metadata over once into the books: **File > Import from Calibre library …** (also in **Complete ▾** in the Metadata area).

1. Choose the folder of your Calibre library, the one with **metadata.db** (in Calibre: right-click the library button > Show folder). Bookbench remembers it. The database is only read, so Calibre may stay open.
2. Bookbench matches the books of the opened folder with Calibre: by the Calibre ID in the book (UUID), the ISBN, or title and first author. Only unique matches count; books without a match are listed on the tab **Not matched**.
3. The table shows every field where Calibre has a different value: book, field, value in the book, value from Calibre. Untick rows you do not want (click on the box or press Space). **Only empty fields** shows only fields that are empty in the book. **Blurbs** adds Calibre's descriptions.
4. If Calibre has own columns (e.g. #subtitle) that are not fields yet, **Add as own fields** adds them ([[metadaten_felder]]); then their values appear in the table too.
5. **Apply ticked** applies the values (yellow), then save with Ctrl+S.

Afterwards switch the Calibre comparison off ([[einst_metadaten]]) if Calibre does not manage the books anymore. Calibre's own fields like date added, rating stars or read status only come along as own columns.
""")),
    ("metadaten", "klappentexte", N_("Blurb"), N_("""
The blurb is below the form in the Metadata area. The text can be edited directly; the divider between form and blurb can be dragged (a double-click puts it back below the form). If the form no longer fits above it, it gets a scrollbar (the mouse wheel scrolls it too).

- Books without a blurb have a **speech bubble** in the list. If Calibre has a description for the book, the status bar says so when the mouse is over it; the filter **Blurb only in Calibre** lists these books.
- **Apply** (Ctrl+Enter) applies the text together with the form, **Discard** restores both from the file. An empty field applied = remove the blurb.
- **Look up** and **From Calibre** are small buttons above the text. **Look up** asks the free sources (in the book's language and the preferred one) and, only if they have nothing, Claude. One blurb found: it goes into the field. Several: a window shows them side by side with the file, Calibre and earlier look-ups, and lets you take one or put the text together from them ([[klappentexte_vergleichen]]). **Complete ▾** in the toolbar looks up all missing blurbs without asking.
- Below the text: where it comes from. This is also saved in the EPUB (meta bookbench:blurb-source) and shown in the Blurb column of the library.

After saving, re-read the book information in KOReader (Cover browser > Extract and cache book information), otherwise Bookshelf still shows the old state.

**More**
- [[suche_filter]]
- [[klappentexte_nachschlagen]]
- [[klappentexte_vergleichen]]
- [[klappentexte_profile]]
""")),
    ("klappentexte", "klappentexte_nachschlagen", N_("Looking up blurbs"), N_("""
**Look up** (one book, above the blurb) and **Complete ▾ > Look up all missing blurbs** (all without a blurb, in the background) go through these steps until one has a text:
- **Google Books**, then **Open Library**: by ISBN, otherwise by title and author; the edition in the book's language is preferred. Free; for Google Books an own key is optional ([[kosten]]).
- **Language**: normally the book's own (dc:language). With another **preferred language** ([[einst_klappentexte]]), e.g. German for your English books, the search goes without the ISBN (it belongs to the English edition) and only finds editions in that language; Claude is told to take the blurb of that edition. Works best where the title is the same in both languages (Eisenhorn); for a translated title use the window Look up … and type the title there ([[metadaten_nachschlagen]]).
- **Claude** with the first source profile that fits the book ([[klappentexte_profile]]): fetches the pages of the profile and copies the publisher blurb word for word. About 1 to 2 cents.

A text that is too short or too long is not taken (limits: [[einst_klappentexte]]). What was found is not applied at once: it is in the text field (red) until you apply it.

**Look up all**
- Skips books for which Calibre has a description - **From Calibre** is there for those, and it costs nothing.
- Asks before starting if Claude could be needed, with the maximum cost.
- Without an API key only the free sources are asked, without an error message.

**When nothing is found**
The message at the end says per source why, and below the blurb the result of the last look-up stays as long as the book has no text:
- **daily quota used up (429)**: Google Books without a key shares one daily quota with everyone else and often answers like this. An own key ([[einst_online]]) gives you your own quota.
- **book found, but no blurb stored**: the source knows the book but has no description (Open Library often).
- **book not found**: no matching title and author (or ISBN).
A quota or network error is not remembered as tried; the next look-up asks that source again.

**Cache**
What was found and what was already tried is in **blurbs_cache.json** ([[dateien]]). Looking up again costs nothing. Another preferred language has entries of its own, so an English hit does not stop the German look-up. If a profile is changed, Claude tries again for the books it covers; the free sources are asked again only after a network error. The cache can be emptied: [[einst_erweitert]].

Claude needs an API key and the package **anthropic** (pip install anthropic): [[einst_online]].
""")),
    ("klappentexte", "klappentexte_vergleichen", N_("Several blurbs found"), N_("""
When **Look up** (above the blurb, or Edit > Look up blurb) finds more than one blurb, a window opens with every version of the blurb of the book - like choosing a cover. **Several books ▾ > Look up blurbs …** opens it for the selected books one after another. The window lists:
- **Not yet saved** (if you changed it), **In the file**, **Calibre** (with the Calibre comparison on) and **Earlier look-up** from the cache ([[klappentexte_nachschlagen]]) - shown at once, no network needed.
- **Google Books** and **Open Library**: in the book's language and in the preferred language ([[einst_klappentexte]]). **Search in:** asks them in another language as well. Free.
- **Claude**: Look up asks it only if the free sources have nothing; in the window only when you press **Ask Claude**, with the source profile that fits the book (the tooltip shows the profile and about what it costs). A hit goes into the cache, an earlier hit there is not replaced.

Versions with the same text are one entry (e.g. "In the file = Calibre"), so you see who agrees. Each entry shows its number of words and how close it is to the result.

**Building the result**
- On the right the chosen version. **Mark differences to the result** highlights the words the result does not have yet; words only in the result are not shown, so the text stays exactly the version.
- Below it the **result**, at first the book's current blurb, and editable. **Use this version** (or a double-click in the list) replaces it; **Insert selection** puts the text selected above at the cursor - so a blurb can be put together from several versions, e.g. the first paragraph from the publisher and the second from Calibre.
- **Apply** puts the result into the book like the blurb field (yellow, Ctrl+S saves, with a backup). The source saved with it is the one of the version you took last. An unchanged result changes nothing. If the book has no blurb and the result is empty, **Apply** takes the version selected in the list.

**Several books**: select them in the list (Ctrl/Shift+click), then **Several books ▾ > Look up blurbs …**; the window searches for each book when it comes up. **Apply and next** (Ctrl+Enter) and **Skip** go through them one after another; the status bar says at the end how many changed.
""")),
    ("klappentexte", "klappentexte_profile", N_("Source profiles"), N_("""
A source profile tells Claude where to look for a blurb. They are set up under Settings > Books > Blurbs > Source profiles ([[einst_klappentexte_profile]]). The **first active profile that fits** the book is used.

**Fields**
- **Applies to**: parts of the publisher, series or author, separated by commas, case does not matter; one match is enough. All empty: every book.
- **Pages to fetch**: addresses with placeholders, one per line, fetched in this order, e.g. https://stormlightarchive.fandom.com/wiki/{title}.
- **Placeholders**: {title}, {author}, {series} become wiki page names (spaces as _); {title_q} and {author_q} are for search addresses (?q=…); {base} is the title without "Omnibus" (lines with {base} are skipped for other books, lines with {series} for books without a series). Lines with unknown placeholders are skipped.
- **Further allowed sites**: Claude may only fetch pages from these and the sites of the addresses above.
- **Section with the blurb**: what the section is usually called there ("Official Description"). A hint for Claude.
- **Topic**: e.g. "Star Wars"; a hint for Claude.
- **Web search**: if no page fits, search once in the allowed sites; a profile without any sites searches the whole web (publisher pages first, then big bookshops) and may search twice.

**Included**
- **Lexicanum (Warhammer 40,000)**: for Black Library / Games Workshop and the Warhammer series. Lexicanum, then the Fandom wiki.
- **Web search**: for all other books.
Both can be changed, switched off or deleted; **Defaults** brings them back.

**Tips**
- A fan wiki for a series ("Fandom") usually has the blurb: one line with {title}, section "Official Description".
- Put specific profiles above general ones; the web search profile belongs at the bottom.
""")),
    ("metadaten", "cover", N_("Cover"), N_("""
The cover is shown right of the form, as large as there is room. **Click on the cover** (also the small one in Table of contents) shows it as large as the screen allows; a second click on the cover, a click into the window or Esc closes it. Choosing another book closes it too. A right-click opens a menu with all cover actions.

- Below the cover: size in pixels, format, file size and where it is in the EPUB.
- **From file …**, **Look up**, **Export …** (saves the cover shown as an image file) and **Discard new** are below the cover; **Complete ▾ > Look up all missing covers** is in the toolbar. A picture can also be dropped onto the cover: a file, a picture dragged out of the browser, or a link to a picture.
- As long as a new cover is not saved, the old one and the new one are shown next to or below each other.
- Books without a cover have a **picture**, covers lower than the limit a **small picture** in the list ([[einst_cover]]); the filters **No cover** and **Small cover** list them.

After saving, re-read the book information in KOReader (Cover browser > Extract and cache book information), otherwise the cover browser still shows the old cover.

**More**
- [[cover_aendern]]
- [[cover_bild]]
""")),
    ("cover", "cover_aendern", N_("Changing and looking up covers"), N_("""
- **From file** takes an image file (JPEG, PNG, GIF, WebP).
- **Look up** searches Open Library, Google Books and Apple Books (free, no key; [[einst_cover_nachschlagen]]) by ISBN, title and author and shows what was found side by side, with size; a click chooses, OK takes it, a double-click takes it at once. Tiny preview images are left out.
- **Complete ▾ > Look up all missing covers** does that in the background for all books without a cover and takes the largest image found. Check them afterwards.
- **Discard** drops the new cover. **Ctrl+S** saves, with a backup as always.

The sources, the smallest height that counts and how many to choose from: [[einst_cover_nachschlagen]].

**Tips**
- Open Library often has large scans, sometimes of another edition (another cover). Google Books has the publisher's image, usually smaller.
- The Edit menu has the same actions while Metadata is shown; **Look up all missing covers** also in the library.
""")),
    ("cover", "cover_bild", N_("What happens to the image"), N_("""
- The new cover keeps the **format** and the **file name** of the old one (a PNG becomes a JPEG if the old cover is a JPEG). That way the manifest and a title page that shows the image stay valid.
- It is shrunk only if it is higher than the limit in the settings (0 = never); it is never enlarged ([[einst_cover]]). If nothing has to be converted or shrunk, the file goes into the book unchanged, byte for byte.
- A book without a cover gets cover-bookbench.jpg next to the content.opf, an entry in the manifest (EPUB 3: properties="cover-image") and <meta name="cover"> (EPUB 2; KOReader reads both).
- Converting and shrinking need **Pillow** (pip install pillow); showing works without it. Without Pillow only an image in the right format can be inserted unchanged.
- Transparent areas become white when converting to JPEG.
""")),
    ("bereiche", "reihen", N_("Book series"), N_("""
All series of the opened folder in one list, each with its books below it (click the arrow or **Expand all**). Books in the same series are found by the series name; upper/lower case and extra spaces do not matter.

**Columns of a series**
- **No.**: lowest and highest number.
- **Author**: the authors of its books (all of them in the tooltip).
- **Read status**: how many books are finished, from KOReader's reading state ([[bibliothek_lesestand]]). Empty as long as Bookbench knows nothing about your reading.
- **Next**: the book you are reading (the one with the lowest number if several), otherwise the first unread one. Books on hold are skipped. In the list of books it is in **bold**.
- **Missing**: missing numbers, numbers that appear twice and books without a number.

**Missing numbers** are the whole numbers from 1 to the highest number that no book has. They are shown in grey between the books where they are missing (e.g. "missing (4)" at 3–6). Numbers with decimals like 0.9 or 1.5 (novellas, short stories between two novels) never count as missing, and they do not fill a gap either: with 0.9, 1.5 and 2, number 1 is missing. A series that starts at 0 is fine. Series numbered above 999 (years and the like) are not checked. A series with missing numbers gets the gap pictogram, in the list and in the sidebar ([[status]]).

**Search and filter**: the search looks in the series name and in titles and authors of its books. Filters: All series, With gaps, Numbers to check (duplicates, books without number), Started not finished, Not started, Finished, and **Books without series** (a plain list of the books that have no series yet).

**Commands**
- **Number series …** (toolbar, or right-click on a series): selects the books of the series in the [[metadaten]] area in the order of their numbers and opens Number series there ([[metadaten_mehrere]]). After the preview the new numbers are applied (yellow) and shown here right away; **Save** (Ctrl+S) writes them.
- Right-click on a series: **Edit metadata of n books** (all books of the series in the Metadata area), **Show series in Library** (library search set to the series name), **Move whole series …** (rename it, or merge it into another), **Collection from series** (a collection with its books in number order, [[sammlungen]]) and **Add to collection**.
- **Move to series ▸** (right-click on books, several with Ctrl+click or Shift+click; also in the library): a submenu with the series - one click puts the books at the end of that series and shows the preview. **Remove from series** takes them out. **Other series or numbering …** opens the window: choose a series from the list or type a new one, and what happens to the numbers - keep them, add the books at the end of the series (after its highest number) or number them from a start value. A collection (omnibus 1–3) keeps its range. An empty series removes series and number. The preview shows every change first; Save (Ctrl+S) writes it.
- Double-click (or Enter) on a book opens it like in the library ([[einst_oberflaeche]]); right-click offers the other places and **Show in Library**. In the library, right-click > **Show series** jumps here.

**Collections (omnibus)**: a book with a range in Metadata (number 1, to 3) covers 1, 2 and 3. It shows "1–3", and below it the books it contains, named after the top entries of its table of contents when there are enough of them (otherwise "in this collection"). Having book 2 on its own as well does not count as a duplicate.

**Series of collections**: collections with a series ([[sammlungen_metadaten]], e.g. 21 omnibuses) appear here too, with "n collections" in the Author column. Their collections stand below by number, missing numbers in grey as for books, and the read status counts the books (and stories) of each collection. A double-click or Enter opens a collection in the Collections area; right-click > Show in Collections.

Series and numbers that are applied but not yet saved already count here.
""")),
    ("bereiche", "sammlungen", N_("Collections"), N_("""
KOReader's **collections** are your own lists of books: Favorites, "To read", a custom omnibus. KOReader shows them in the file manager (Collections) and Bookshelf can show them as shelves. A book can be in several collections; it stays where it is, a collection only points to it.

**Where they are saved**
- In a **library on this computer** ([[bibliothek_rechner]]) in its .bookbench/library.json. The sync in the E-reader area takes them to the e-reader and brings changes made there back ([[kobo_abgleich]]).
- With the **e-reader** opened directly: in KOReader's settings/collection.lua on the e-reader, backed up before every change. KOReader reads it when it starts next.
- In any other folder there are no collections.
Every change is saved at once (no Save needed).

**On the left** the collections, Favorites first; collections with a series follow below the series name (bold), sorted by their number. **Rename …** and **Delete** below the list (the books stay; Favorites cannot be renamed or deleted); a new one with **New collection …** in the toolbar or by right-click.

**On the right** the entries of the selected collection in reading order, with series and read status. Drag entries to another place, or use **Move up** / **Move down**. **Add books …** chooses books from the library (several with Ctrl+click), **Remove** (or Del) takes entries out of the collection. **Sort by series number** sorts by series and number. A double-click opens a book. Once Bookbench has set the order, KOReader shows the collection sorted by hand, in that order.

**Series, blurb and cover** of a collection ([[sammlungen_metadaten]]): the fields above the entries.

**Stories in anthologies** ([[sammlungen_geschichten]]): **Add story …** picks a book and an entry of its table of contents. The story then is an entry of the collection like a book.

**From other areas**: right-click in the library or in Book series > **Add to collection** (an existing one or a new one); in Book series also **Collection from series**.
""")),
    ("sammlungen", "sammlungen_metadaten", N_("Series, blurb and cover of a collection"), N_("""
KOReader itself only knows the name of a collection. Bookbench adds a **series** with a **number**, a **blurb** and a **cover** - e.g. 21 omnibuses as the series "Horus Heresy Omnibus", #1 to #21. KOReader shows them with Bookbench's patch **2-bookbench-collections** on the e-reader.

**In Bookbench** (Collections area, above the entries of the selected collection):
- **Series** (pick one of the series of your other collections or type a new one) and **Number** (decimals allowed; only with a series - the up arrow on an empty field starts after the highest number of the series). **Blurb**: any text. **Apply** saves the three. Until then the input is a draft of this collection: it stays when you add books, drop a cover or switch to another collection and back; a star after **Apply** (in bold) shows that something is not applied, and closing Bookbench asks. The divider between these fields and the entries can be dragged.
- **Cover** on the right, used like the cover in Metadata: a click shows it as large as the screen allows (a second click closes it), right-click opens the menu, a picture can be dropped onto it. Below: size and format, **From file …** (JPG or PNG), **From a book …** (the cover of a book of the collection), **Export …**, **Remove cover**. There is no looking up (a collection you made yourself is nowhere online), and the cover is saved at once, like everything in collections. The panel can be made wider or narrower with the divider. The picture is stored in the library (.bookbench/covers) or on the e-reader (settings/bookbench_covers); the sync copies it along.
- The list of collections groups them by series: first the collections without a series, then each series as a bold heading with its collections below, sorted by number.

**In KOReader** (with the patch):
- In the list of collections a **series is one entry**, with a folder symbol and the number of its collections. Tapping it shows its collections, sorted by number (shown on the right). The return arrow at the bottom goes back to all collections; coming back from a collection of a series lands in its series again.
- A collection of a series shows "Series · #3" under its title.
- **About this collection**: long-press a collection in the list, or the menu button (top left) inside the collection. Shows the cover, the name, series and number and the blurb; a tap closes it. **Collection options …** leads to KOReader's own menu.
- Collections without series, blurb or cover look as usual.

On the e-reader: settings/bookbench_collections.lua (written by Bookbench) and the pictures in settings/bookbench_covers.
""")),
    ("sammlungen", "sammlungen_geschichten", N_("Stories in anthologies"), N_("""
A KOReader collection can only hold whole files. With Bookbench's patch **2-bookbench-collections** on the e-reader it can also hold a story inside an anthology - without cutting the story out into a file of its own.

**In Bookbench**: **Add story …** in the Collections area. On the left the books (the search also looks into their tables of contents), on the right the table of contents of the selected book. One entry = the story runs to the next entry of the same or a higher level; several entries in a row = a story with parts, from the first to the last. A double-click on an entry adds it right away. The title is that of the entry, it can be changed. Entries are matched in KOReader by their title (and which one it is, if the title appears more than once), so **save** changed chapter names before syncing.

**On the e-reader** (patch needed - **Install patch** in the Collections area when the e-reader is opened directly, or Extensions; it also removes the older 2-bookbench-stories):
- The collection shows the story at its place, with "in <anthology>" and ✓ or a percentage once it was read.
- Tapping opens the anthology right at the start of the story, or where you stopped. The story has a **reading position of its own**: the anthology keeps its own (KOReader's progress of the anthology is put back when you leave the story).
- At the **end of the story** (when you turn past its last page) a window offers: **Next: …** (the next entry of the collection, book or story), **Back to "collection"**, **Read on in this book** (leave the story and go on in the anthology from here) and **Back to the last page**.
- **Long-press** a story: open it, open the book normally, mark it read or unread.
- Arranging a collection by hand in KOReader keeps the stories at their new place until Bookbench writes the collection anew.

**Reading state**: the patch notes progress and "read" per story in settings/bookbench_stories_state.lua on the e-reader. Bookbench shows it in the Collections area when the e-reader is opened directly.

**Renaming in the table of contents**: a story is found by the name of its entry. When you rename that entry in Table of contents and save, the stories in the collections follow the new name (a title of your own stays), on the e-reader the reading state of the story too. Renaming the entry outside Bookbench (e.g. in Calibre) loses the story - add it again.

**Limits**: only reflowable books (EPUB, KEPUB). The time KOReader's statistics count goes to the anthology. Bookshelf's collection shelves show only the books, not the stories.

The files on the e-reader: settings/collection.lua (the books, as KOReader knows them), settings/bookbench_stories.lua (the stories, written by Bookbench), settings/bookbench_stories_state.lua (written by the patch).
""")),
    ("bereiche", "statistik", N_("Reading statistics"), N_("""
How much you read, and when: reading time, pages, finished books and pace per day, month or year, from KOReader's reading statistics. Bookbench only **reads** them, nothing is written to the e-reader.

**Where the numbers come from**
- **Reading time and pages**: KOReader's statistics plugin records every page you turn, with the time and how long it was open (settings/statistics.sqlite3 in the KOReader folder; the plugin must be on: KOReader > Tools > Reading statistics). Bookbench adds them up per day and book. A page counts once per day and book, even if you go back to it.
- **Finished books**: from the reading state ([[bibliothek_lesestand]]) - the day KOReader marked the book as finished. Only books of the opened folder count.
- **Folder on the e-reader** (or the e-reader itself): read fresh. **Library on this computer** linked with the e-reader ([[kobo_abgleich]]): Bookbench notes the statistics in library.json each time the e-reader is connected, so you see them without it; top right says from when and from which e-reader. Other folders: no statistics.
- **Reload** (toolbar) reads them again.

**Period and bars**
- **Period**: the last 30 days (one bar per day), the last 12 months, a single month (its days), a single year (its 12 months) or all years (one bar per year). For a month or a year, **‹** and **›** go to the previous or next one.
- **Bars show**: reading time, pages, finished books or pages per hour. The tooltip of a bar shows all four values.
- **Click a bar** to see only that day, month or year in the figures and the table; click it again or press Esc for the whole period. A **double-click** goes one step finer: a year shows its months, a month its days.
- **Show as** (only for a single month): bars or a **calendar** - one square per day, the stronger the colour, the more you read; the number in the corner is the value chosen under Bars show. Click a day to select it.

**Figures** (for the period or the selected bar)
- Reading time, pages, finished books.
- **Pages per hour**: pages divided by reading time. KOReader's pages depend on font size and margins, so the pace changes when you change them.
- **Reading days**: days with any reading; **per reading day**: average reading time on such a day.
- **Longest streak**: most reading days in a row within the period. **Current streak**: reading days in a row up to today (or yesterday, if you have not read yet today), always over all days.

**Table**: one line per book read in the period - reading time, pages, pages per hour, number of days, last day read, read status and **time left**: for a book you are reading, the rest of the book at its own pace (or the overall pace if it has too little time recorded). Click a header to sort. A double-click (or Enter) opens the book like in the library. Books shown in grey are only known from the statistics: they are not in the opened folder (deleted, or on the e-reader only).
""")),
    ("bereiche", "woerterbuch", N_("Dictionary"), N_("""
Your own dictionaries for KOReader: read, edit, fill missing terms, build from a wiki, build the files. The dictionary is chosen at the top; Bookbench remembers all that were ever opened or created.

**Types**
- **from a wiki**: a database like the one of wikidict.py (wikidict.sqlite in the working folder; wh40kdict.sqlite from earlier versions is still recognized). Entries come from wiki articles ([[woerterbuch_aufbau]]), plus your own.
- **own entries**: a database without a wiki; entries by hand or from Claude, missing terms from the lookup history and from the books (frequent names).
- **StarDict folder**: a finished dictionary without a database, e.g. a copy on the go, one from the e-reader or from the web. That is enough for reading and editing.

**New …** creates a dictionary (working folder, name in KOReader, file name, topic for Claude, for wiki dictionaries the wiki address and optionally a second site for cross-checking). **Open …** takes a working folder (with wikidict.sqlite) or a folder with an .ifo file; it also searches below (also under .adds), so e.g. the root of an e-reader backup is enough. With several matches you get a choice. **Properties …** changes name, topic, spoilers and the books filter. The **✕** next to the choice only takes it out of the list (after asking), the files stay; **Open …** then starts in its folder and brings it back. **Dictionary > Delete dictionary …** moves its working folder to the backup folder (subfolder Gelöschte Wörterbücher), from where Open … brings it back; copies on the e-reader stay. Renaming: **Properties …**, name and file name apply at the next build.

**More**
- [[woerterbuch_anzeigen]]
- [[woerterbuch_bearbeiten]]
- [[woerterbuch_aufbau]]
- [[woerterbuch_unterwegs]]
""")),
    ("woerterbuch", "woerterbuch_anzeigen", N_("Views and missing terms"), N_("""
- **Entries**: everything in the dictionary. The search also finds other names ("Strider" finds Aragorn).
- **Missing terms**: names from the books without an entry (from the step Search books) and **words that were looked up in KOReader and are missing** (dictionary pictogram in the list, first). The lookup history comes from the connected e-reader, otherwise from the newest backup of the KOReader settings ([[kobo_sicherungen]]). Everyday words in lower case are left out.
- Which looked-up words belong to which dictionary is decided by the searched books and the **books filter** in the properties (parts of title, series or author). Without either, all of them belong.
- **Ignored and removed**: terms that no longer count as missing, and entries taken out; **Remove** or **Bring back** brings them back.
- **Steps** (only with a database): [[woerterbuch_aufbau]].
""")),
    ("woerterbuch", "woerterbuch_bearbeiten", N_("Editing entries and Claude"), N_("""
**Editing**
- Form: name, category, short description, other names (comma-separated; KOReader also finds the entry under these), sections (a line with **#** is the heading, the text below it). Below that the preview of how the entry looks in KOReader.
- Entries from other dictionaries that do not have this structure are edited as **HTML** or **text**.
- **Apply** (Ctrl+Enter) saves your own version (yellow), **Discard** undoes changes in the form (red = not applied). Own versions always win, even if things are summarized again later. **Discard own version (original)** (Dictionary menu) discards them. **New** adds a term by hand.

**Claude ▾** (for the chosen term; the result is always a draft to check; topic and spoilers from the properties)
- **Search the web**: web search anywhere, text only from the pages found, which are given as the source in the entry. About 2-4 cents.
- **Summarize from a page**: give an address, Claude reads only that page.
- **From own knowledge**: without a source; the entry says "unverified", the list shows the dictionary pictogram.
- If Claude finds the full name ("Baggins" -> "Bilbo Baggins"), the searched name becomes another name of the entry.

Costs and what is sent: [[kosten]].
""")),
    ("woerterbuch", "woerterbuch_aufbau", N_("Steps and building"), N_("""
**Steps** (the steps of wikidict.py, with status, options and output; **Cancel** stops at the next intermediate step, what was done so far stays saved)
- **1. Load titles**: all article titles of the wiki.
- **2. Search books**: a books folder (searched with all subfolders), or **From the library**: chosen books of the opened library (**Choose books …**, **All**); finds the titles in the books, names without an article become gaps. The book text never leaves the computer. Only the books searched now are updated: searching just your new books keeps the terms of the books searched before.
- **3. Load articles**: only the ones that occur.
- **4. Summarize**: Claude writes the entries; batch costs half as much but takes time (usually under an hour, at most 24 hours) and shows 0 done until the whole batch is finished. Cancelling is fine: the batch keeps running at Anthropic and the next Summarize collects it. The estimated cost is asked for confirmation first.
- **5. Cross-check**: compare with the second site and fill gaps from there.
- **6. Build**: the first time asks for the folder, then builds into it again and again (shown next to the step). **Dictionary > Build into another folder …** chooses a new one.
Dictionaries without a wiki only have Search books and Build. The packages requests, mwparserfromhell, wordfreq and anthropic are needed.

**Build** writes the dictionary files: for databases into the folder of the last build (you are asked the first time), for StarDict folders into the folder itself, backed up first (backup folder, subfolder Wörterbücher). Then copy them to the e-reader ([[kobo_woerterbuecher]]) and restart KOReader. Green = built since opening.

wikidict.py on the command line also includes your own entries when building.
""")),
    ("woerterbuch", "woerterbuch_unterwegs", N_("On the go without a database"), N_("""
Open the StarDict folder (e.g. the copy on the e-reader or on a stick) and edit it. Bookbench records the changes in **bookbench.json** in this folder (it does not go to the e-reader).

Back home in the database: Properties > **Take changes from a StarDict folder**, otherwise the next build overwrites them.
""")),
    ("bereiche", "kobo", N_("E-reader"), N_("""
Shows the connected e-reader with KOReader - Kobo, Kindle or PocketBook: model, drive, firmware, KOReader version, free space.

**Detection**
- Automatically every few seconds ([[einst_kobo]]), by the folders in the root of a drive ([[kobo_geraete]]). Copies of the e-reader on the hard disk (backups with a .kobo folder and the like) do not count, only the root of a drive.
- Searched: on Linux /run/media, /media and /mnt, on Windows all drives; also the opened books folder and the folders above it.
- With several connected e-readers a list appears next to the name.

**Books: computer ↔ e-reader** (top): compares the library on this computer with the e-reader and copies changes in both directions ([[kobo_abgleich]]).

**Books** opens the whole e-reader in Library, Table of contents and Metadata. Then metadata.calibre is found automatically too.

**When connecting** Bookbench opens the books on the e-reader by itself if no other folder is open; otherwise it asks. If the e-reader is linked with a library on this computer, that library is opened instead and compared. Can be changed: [[einst_kobo]].

**More**
- [[kobo_abgleich]]
- [[kobo_geraete]]
- [[kobo_sicherungen]]
- [[kobo_woerterbuecher]]
- [[kobo_auswerfen]]
""")),
    ("kobo", "erweiterungen", N_("Extensions: patches and plugins"), N_("""
Third-party **patches** (koreader/patches) and **plugins** (koreader/plugins) on the e-reader and in the KOReader profile: switch them on and off, add and delete them, see where they come from and update them, and find new ones in the catalog ([[erweiterungen_katalog]]). The page is below **KOReader** in the sidebar. KOReader's own plugins are not listed; Bookbench's patches are, also where they are missing ([[bookbench_patches]]).

**The tab Installed**: name, kind, stage (patches), place (e-reader or KOReader profile), on/off, source, state. Columns can be dragged wider and moved; a right-click on the header shows or hides them (**Reset columns** goes back). Both tabs remember this, and the tab shown last opens again. **Place**, **Show** (all, updates available, without source, switched off, different at the other place) and the search field narrow it down. Below: description, version, source with a link, when it was last checked, the path.
- **Stage** is the first digit of a patch's file name, when KOReader runs it: early once after an update (0), early (1), late after the start (2), before quitting (8), when quitting (9). Files without such a number or without .lua never run and are not listed.
- **On/off** like KOReader, at once: a patch is renamed to ….lua.disabled, a plugin is entered in plugins_disabled (settings.reader.lua). **Switch off all patches** is KOReader's main switch (file .patches_disabled), for each place. In the KOReader profile the workbench restarts after every change; on the e-reader KOReader takes it over at its next start.
- ⚠ marks a patch of the profile that failed in the workbench; select it to see KOReader's message. Many patches need the e-reader (a Kobo-only function, the frontlight …) and can never run on the computer - that says nothing about the e-reader.
- **Source code …** shows a patch (or a plugin's main.lua) read-only. **Add patch …** copies a .lua file from the computer (without a number it gets "2-", otherwise KOReader would never run it). **Delete …** removes a patch or plugin after a backup.
- **Install** (only for Bookbench's patches that are missing at a place) copies it there.
- **To the e-reader** copies the selected patches and plugins from the KOReader profile onto the e-reader (and **To the KOReader profile** the other way), with their source; what is there already goes to the backup folder first. That way you can try a patch in the workbench first. Shown when both places are there. The e-reader and the KOReader profile each have their own copy: if the same patch or plugin differs between them, the state column says **newer: …**, **older: …** or **differs: …** (by the version in _meta.lua, otherwise by the date of the files), and the details name the button that brings them level. All other changes of the profile: **To the e-reader …** in the KOReader area ([[vorschau_rueckweg]]).

**Source**: Bookbench can only look for updates if it knows the repository.
- **Suggest sources** (toolbar) looks for all without one: Bookshelf and Bookends are known; plugins are looked up in KOReader's list of third-party plugins (github.com/koreader/contrib), then by searching GitHub for a repository of that name (the one with the most stars); patches by their file name in known patch collections.
- **Source …** (or double-click): paste the address of the repository (https://github.com/owner/repo), of the file or folder, or just owner/repo. With the address of a file or folder on a branch (…/blob/dev/…) Bookbench stays on that branch.
- **Remove source** forgets it. The sources are kept on the e-reader / in the profile (settings/bookbench_extensions.json), so they stay with the device. What is installed from the catalog gets its source at once.

**Updates**: Bookbench does not compare version numbers but the files themselves: it asks GitHub for the checksums of all files of the latest release (without releases: of the main branch) and compares them with the files on the e-reader. A file that differs or is missing = update.
- **Check for updates** (toolbar); with *Settings > Updates > Check for updates when the e-reader is connected* (on by default) it also happens on its own when the e-reader is connected, at most once an hour. Updates are shown in the status line and with a symbol at Extensions (or at KOReader); a double-click on the symbol shows only the updates.
- **Update** (selected) and **Install all updates**: patch = the file is replaced (switched off stays off); plugin = the changed files are written, files that only exist on the e-reader stay (some plugins keep data in their folder). Before that the old file or folder goes to the backup folder (a folder as ZIP).
- KOReader loads new versions at its next start: eject the e-reader first. In the KOReader profile the workbench restarts.

**GitHub's limits**: without logging in GitHub allows 60 requests an hour per internet connection (searching: 10 a minute); checking costs one or two requests per repository. If the limit is used up, the status line says until when. With your own GitHub token (Settings > Online services; no rights needed) the limit is 5,000 an hour. Or switch off **Ask GitHub by itself** (top right in Extensions, or Settings > Online services): then Bookbench only asks GitHub when you press a button - no check when the e-reader is connected, the catalog from the last download, a README only with **Load README**.

Patches and plugins are other people's code that runs on your e-reader: Bookbench shows where they come from, but cannot vouch for them.
""")),
    ("kobo", "erweiterungen_katalog", N_("Extensions: catalog"), N_("""
The tab **Catalog** of [[erweiterungen]] lists KOReader plugins and patch collections on GitHub: the plugins of KOReader's list of third-party plugins (github.com/koreader/contrib) and what a GitHub search finds (topics koreader-plugin, koreader-user-patch, koreader-patches; names like ….koplugin or KOReader.patches). Forks are left out. The catalog is kept for a day; **Reload catalog** asks GitHub again.

- **Install to**: the e-reader or the KOReader profile (only the places that are there). **Show**: all, plugins, patch collections, not installed. **Only Latin script** (on by default) hides entries whose name and description are mostly in other scripts (Chinese, Cyrillic …); it does not recognise languages. The search field looks in name and description. The column **Installed** names the places where it already is. Entries only from KOReader's list have no description and stars at first; they are fetched from GitHub when you click the entry (one request).
- On the right the README of the repository (without pictures); if the plugin is in a subfolder of the repository, the folder is named and only it is installed. For a patch collection also the list of its patches (✓ = already installed from there). Select one or more patches, **Install** copies them; **Source code …** (or double-click) shows one first.
- **Install** for a plugin fetches the repository (latest release, otherwise the main branch) and writes the plugin folder (the one with _meta.lua) to koreader/plugins; a plugin of the same name goes to the backup folder first.
- Everything installed gets its source at once, so "Check for updates" knows it. If a patch mentions a plugin that is not installed at that place, the status line says so; if a collection has an icons folder, the patches may need those icons (copy them by hand into koreader/icons).
- **Open on GitHub** opens the repository in the browser.

Searching GitHub without a token is limited to 10 requests a minute; if the limit is used up, the catalog shows what it found so far (at least KOReader's list).
""")),
    ("kobo", "bookbench_patches", N_("Patches from Bookbench"), N_("""
Patches Bookbench brings along. [[erweiterungen]] lists them at every place, also where they are missing (state "Not installed"; **Install** copies them); an update copies the version of this Bookbench. They are also attached to every Bookbench release on GitHub, for copying into koreader/patches on the e-reader by hand.
- **2-bookbench-subtitle**: reads the subtitle and calibre's custom columns straight from each EPUB on the e-reader. Bookshelf gets the token **%subtitle** (top panel, list lines, cover labels, [if:subtitle]); **%calibre{name}** in Bookshelf and Bookends also finds columns stored in the book, without calibre's metadata.calibre (a value in the book wins). Subtitle = the column #subtitle, otherwise the EPUB 3 subtitle. Bookbench writes these columns into the book when you edit them in Metadata. In Bookshelf's top panel (hero card) **[size=-6]** (or +2, or 12) in the Title, Author or Metadata line starts a smaller (larger) line below, not bold - Bookshelf itself ignores size tags there. Example Title line: %title[size=-6][if:subtitle]%subtitle[/if]. The patch hooks into Bookshelf's and Bookends' insides; if a new version changes them, the values stay empty and nothing else breaks.
- **2-bookbench-collections** (replaces the older 2-bookbench-stories): collections with series, number, blurb and cover - a series is one entry in KOReader's list of collections, like a folder ([[sammlungen_metadaten]]) - and stories inside anthologies as entries of a collection, opened right inside the anthology with a reading position of their own ([[sammlungen_geschichten]]).
- **2-bookbench-screensaver**: sleep screen with a picture and a message - the picture moves into the free space next to the message instead of lying under it. Switch and options on the page Sleep screen ([[vorschau_sperrbildschirm]]). It only adjusts how KOReader puts picture and message together; if KOReader changes that, the sleep screen looks as without the patch.

Bookbench's internal patches for the workbench (1-bookbench-desktop, 2-bookbench-workbench) are not listed.
""")),
    ("kobo", "kobo_abgleich", N_("Syncing books"), N_("""
At the top of the E-reader area: the books of the library on this computer ([[bibliothek_rechner]]) compared with those on the connected e-reader. You can edit on both sides; the sync brings them together.

**Linking**
- **New library from e-reader** links the new library with this e-reader at once.
- Otherwise **Link library …** chooses the folder. The link is remembered per e-reader (serial number; Kindle/PocketBook: kind, model and drive name) and noted in the library's library.json. **Other library …** changes it.

**When it is connected**
The linked e-reader is compared with the library each time it is connected. Settings > E-reader ([[einst_kobo]]) can instead sync the safe things right away - new books, books changed on one side only, renamed books - without asking; deleted books and books changed on both sides always stay in the list for you to decide, and so do books with unsaved changes in the opened library. With this setting saving (Ctrl+S) syncs right away too, as long as the e-reader is connected: edit, save, done. Or switch it off and compare with the button.
The list also refreshes on its own: after saving or reading in the library or the e-reader again (e.g. after deleting or adding books), and when you open the E-reader area and the last comparison is more than a minute old (changes made in KOReader or a file manager).

**Reading state**
When the linked e-reader is connected, Bookbench also reads KOReader's reading state (status, progress, reading time) and notes it in the library ([[bibliothek_lesestand]]). Nothing is written to the e-reader for that.

**How changes are found**
After every sync Bookbench notes for each book its size and date on both sides and a checksum of its content (.bookbench/abgleich.json in the library folder). Next time each side is compared with that note, so it is clear on which side a book changed. A different date alone does not count: the e-reader's file system stores times in local time with a 2-second grid, after the switch to summer time all files can look an hour off. The checksum is only computed when size or date differ, so the e-reader is not read completely every time.

**The list** (only books with something to do)
- **new on the computer** → to the e-reader (checked). **only on the e-reader** → to the computer (checked).
- **changed on the computer** / **changed on the e-reader**: copied to the other side (checked).
- **changed on both sides**: *Leave as it is* by default; choose which side wins. Below the list the differences: title, authors, series and other metadata, chapter names and number, which files in the EPUB differ.
- **deleted on the e-reader** / **deleted on the computer**: deleting it on the other side is offered, but not checked. Or copy it back. Deleted books go with their KOReader data (.sdr) to the backup folder, subfolder Gelöschte Bücher; Edit > Undo last deletion brings them back.
- **renamed on the computer** / **renamed on the e-reader** (old name → new name): moved by Rename by folder scheme ([[bibliothek_umbenennen]]), or renamed elsewhere (a file manager, KOReader) - then Bookbench recognises it because the new file has exactly the content of the old one. **Rename on the e-reader** / **Rename on the computer** (checked) moves it on the other side as well, with KOReader's data, history and collections. If you also changed the book on the computer since the last sync (saved metadata, then renamed), the new version goes across with it; changed on both sides, it is shown as such at the next comparison.
- Selecting a row shows what differs or what the state means.
- **Collections** ([[sammlungen]]) are in the same list, after the books, as "Collection: name", with the same states: new, changed on one side, changed on both sides, deleted. For a collection only the books that are on the e-reader count; a book of the collection that is not synced yet is not a difference (KOReader drops entries whose file it cannot find). Before collection.lua on the e-reader is changed, it is backed up.

**Sync n books** (also in the toolbar) asks first, then copies. Always to the same path, so KOReader's .sdr folders (reading position, highlights) fit; they are never touched, not even when deleting. A file that is overwritten or deleted goes to the backup folder first ([[einst_speichern]]). Books with unsaved changes in the open library are not overwritten, renamed or deleted. Afterwards the library is read again and compared once more.

Every copy is checked against the original (size and checksum) before it replaces the old file; if it does not match, the book is reported and stays as it was. If something cannot be read while comparing (a folder without access, the e-reader pulled out), comparing fails with a message: then nothing is offered for deletion and the sync state stays unchanged.

**When it runs**
- When the e-reader is connected: the linked library is opened instead of the books on the e-reader (or asked, [[einst_kobo]]), then compared. The result goes to the status bar; the sidebar shows **two arrows** (books to sync) and **arrows against each other** (changed on both sides) at Library and E-reader.
- After saving in the library, and with **Compare**.
""")),
    ("kobo", "kobo_geraete", N_("Kobo, Kindle, PocketBook"), N_("""
KOReader keeps its settings in its own installation folder. Where that is depends on the device:

- **Kobo** (and tolino from 2024 on, Kobo hardware): folder **.kobo** in the root, KOReader in **.adds/koreader**, extra fonts in **fonts**. Model, serial number and firmware come from .kobo/version; an unknown model shows the number on the type plate (e.g. N428) instead.
- **Kindle**: folders **documents** and **system** in the root, KOReader in **koreader**, extra fonts in **fonts**.
- **PocketBook**: folder **applications** (with **koreader** inside) and **system/config**, KOReader in **applications/koreader**, the device's own fonts in **system/fonts**.

Kindle and PocketBook put no readable model data on the drive; the area then only shows the kind of device. For the KOReader workbench choose the model by hand if needed ([[vorschau_bildschirm]]).

Newer Kindles and Android devices only connect via MTP and do not appear as a drive, so they are not found. On Linux a file manager can still copy their files to a folder on the computer; open that folder or use it as the dictionary source. On Windows there is no way from the program.

Only the Kobo was tested on a real device so far; Kindle and PocketBook follow the KOReader source code.
""")),
    ("kobo", "kobo_sicherungen", N_("Backups of the KOReader settings"), N_("""
- **Back up** packs the parts ticked on the right into a ZIP file in the subfolder **KOReader** of the backup folder (KOReader_YYYYMMDD_HHMMSS.zip). The newest backups are kept ([[einst_speichern]]). If something on the e-reader cannot be read, a message says that the backup is incomplete and what is missing.
- **Restore** (or double-click) writes the ticked parts from the selected backup back. Files with the same name are overwritten, others stay. The current state is backed up first (reason "before restoring"); if that is not possible completely, nothing is restored. The backup is checked completely before anything is written; if it is damaged or the e-reader is pulled out halfway, the previous state is put back and a message says so.
- When a backup is selected, the status bar shows its contents, device and KOReader version; backups from another device are pointed out.

**Parts**
- **Settings**: settings.reader.lua, defaults.custom.lua.
- **Statistics and plugin data**: folder settings - reading statistics, history, Bookends presets (settings/bookends_presets), Silverfish.
- **Book data**: the .sdr folders next to the books - reading position, highlights, notes.
- **Style tweaks and patches**.
- **Kobo settings**: Kobo eReader.conf of the Kobo software (off by default, only on a Kobo).

A backup notes the kind of device. It can be restored to another kind (e.g. from the Kobo to a Kindle): the KOReader folder then lands where KOReader is on the connected device. Folders stored in the settings (home folder, last book) still point to the old device; KOReader asks for them again if needed.

After restoring, KOReader takes over the files at the next start, i.e. after ejecting. KOReader writes its settings when it closes; changing something on the e-reader without closing KOReader overwrites the restored state.

The KOReader area can take its profile from a backup too ([[vorschau_profil]]).
""")),
    ("kobo", "kobo_woerterbuecher", N_("Copying dictionaries"), N_("""
- **Choose source**: a folder on the computer somewhere inside which the dictionaries are ([[einst_kobo]]). It is searched up to 8 levels deep (at most 5000 folders; hidden folders like .adds are searched too, so a copy of the e-reader works as well; only large folders without dictionaries like .git, .cache, AppData, Windows and KOReader's plugins, fonts, cache are skipped). A dictionary is a folder with an .ifo file, e.g. My-Dictionary. If there are several folders with the same name, the one with the newest .ifo wins; the column **Folder in the source** shows which one was found.
- Status of each dictionary: **up to date**, **outdated on the e-reader** or **missing on the e-reader** (both red), **only on the e-reader**.
- **Dictionary** (toolbar) copies the selected ones, without a selection all that are not up to date, to data/dict/<name>/ in the KOReader folder (Kobo: .adds/koreader/data/dict). Files in the target that no longer exist in the source are deleted there. New files are copied completely first and only then swapped in; if that fails, the previous version of the dictionary stays.
- **Double-click** opens the dictionary in the Dictionary area: the registered one that was built into this folder, otherwise the folder from the source itself. A dictionary that is only on the e-reader is opened there after asking; changes are then saved on the e-reader.
""")),
    ("kobo", "kobo_auswerfen", N_("Ejecting"), N_("""
**Eject** unmounts the e-reader (Linux: udisksctl, Windows: like "Eject" in Explorer). Then the cable can come off.

If something was written to the e-reader in this session (backup restored, dictionary copied, books saved), the program reminds you when quitting. The reminder can be switched off: [[einst_kobo]].

**Library on the e-reader**
If the opened library is on the e-reader and has unsaved changes, Bookbench asks before ejecting: save, discard or cancel. After ejecting, the library is closed.

If the e-reader disappears without ejecting (cable pulled), a bar above the areas says so. The library stays visible, but saving is refused until the e-reader is back; the changes stay in memory as long as Bookbench is open. **Close library** in the bar (or in the File menu) or **Reload** discards them.

**If ejecting fails**
On Linux ejecting fails while a program still has a file or folder on the e-reader open, often the file manager that opened when the e-reader was connected. Bookbench first tries three times (thumbnails or the file search often let go by themselves), then lists these programs and offers **Retry**. Only your own programs can be seen.
- Dolphin: change to another folder, also in other tabs and in the terminal panel, or close the window.
- Dolphin's terminal panel (F4) follows the folder shown in Dolphin and keeps running when it is hidden: Bookbench then names the terminal panel in a Dolphin window. Opening another folder in Dolphin moves it away.
- That KDE opens the file manager when the e-reader is connected can be switched off in the KDE system settings (removable storage / device actions).
""")),
    ("bereiche", "vorschau", N_("KOReader"), N_("""
The **KOReader workbench**: the desktop KOReader runs invisibly in the background with the settings from your e-reader and shows the page or the start screen as it looks on the device - font, margins, headers and footers from Bookends, the shelves of Bookshelf, style tweaks and patches. On Windows it needs an unofficial port, because KOReader itself has no Windows version (see below).

**Installing KOReader on Linux and macOS** (optional, only needed for this)
- Arch/EndeavourOS: **yay -S koreader-bin**
- Flatpak: **flatpak install flathub rocks.koreader.KOReader**
- or put the AppImage from github.com/koreader/koreader/releases into ~/Applications or ~/Downloads
- or KOReader menu > **Install or update KOReader …** (button **Install KOReader** while none is found): Bookbench downloads the newest AppImage into ~/Applications; the same entry updates it later
It is searched in this order: own path ([[einst_vorschau]]), koreader in PATH, macOS applications folder, AppImage, Flatpak.

**Installing KOReader on Windows** (optional)
- KOReader itself has no Windows version. There is a native port (no WSL, nothing else to install): **github.com/yiuf63/koreader-windows/releases** (64-bit, Windows 10 1903 or newer). It is not made by the KOReader project.
- Easiest: KOReader menu > **Install or update KOReader …** (button **Install KOReader** while none is found) downloads the newest port into AppData\\Local\\Programs\\KOReader; the same entry updates it later.
- By hand: unpack the ZIP, e.g. into Downloads or AppData\\Local\\Programs. The folder name must contain "koreader" (as in the ZIP), otherwise choose koreader.exe yourself ([[einst_vorschau]]).
- It is searched in this order: own path, koreader in PATH, koreader.exe in a KOReader folder under Downloads, Desktop, Documents, AppData\\Local\\Programs, Program Files or C:\\.
- The fonts of the e-reader lie in the profile under share\\AppData\\Local\\Microsoft\\Windows\\Fonts: KOReader for Windows looks for user fonts there.
- Books whose files all lie at the top level of the EPUB (typical for Calibre) lose their table of contents in the Windows port (all entries on page 0, Bookends' chapter tokens go wrong). The workbench therefore moves the content of its own copy into a subfolder; your book stays untouched.

KOReader menu > **Find KOReader** after installing.

**More**
- [[vorschau_werkbank]]
- [[vorschau_lesen]]
- [[erweiterungen]]
- [[vorschau_bookends]]
- [[vorschau_bookshelf]]
- [[vorschau_profil]]
- [[vorschau_rueckweg]]
- [[vorschau_starten]]
- [[vorschau_bildschirm]]
""")),
    ("vorschau", "vorschau_werkbank", N_("Workbench"), N_("""
**View**
- **Reading page**: the chosen book, opened. ◀ and ▶ turn pages, so does a click into the picture (left third back, otherwise forward, as on the e-reader) and the arrow keys once the picture has the focus.
- **Start screen**: KOReader without a book - the file browser or Bookshelf, whatever the profile starts with. **With sample books** shows eight sample books with covers; **with the opened library** shows the books of the library opened in Bookbench, with their reading progress (from the book data next to the books) and the most recently read ones first - Bookshelf's top area then shows your current book. The book selected under **Book** counts as the one read last. Nothing is written into the library. The same choice is on the Bookshelf page.
- Covers: KOReader reads them from the books in the background, the first time for every book. Bookbench keeps KOReader's cover cache between restarts (vorschau/werkbank-cache) and takes new pictures after 1.5, 4, 8 and 15 seconds; **New picture** takes one at any time.

**Tapping in KOReader**
- On the start screen a click into the picture is a tap at that spot - Bookshelf's shelf buttons (Home, Recent, Series …), its menus, a book. A right-click is a long press.
- On the reading page a click turns pages; Ctrl+click taps (for example to open KOReader's menus), right-click is a long press.
- **Swiping**: drag with the left mouse button held down; KOReader gets a swipe in that direction. The **mouse wheel** turns pages on the reading page; on the start screen it swipes up or down (with Shift sideways), for example to scroll Bookshelf's lists.
- If KOReader does not get to the book within 5 seconds (a question, an unsupported file …), Bookbench says what is on top and shows KOReader's screen; a click taps there, so a dialog can be answered.
- Books named .kepub (without .epub) are opened as .kepub.epub; KOReader does not know the shorter ending.

**Book**
- **Sample text** (default): three chapters of Lorem ipsum with title, author and series, enough for the Bookends placeholders.
- A book of the opened library, or **Other file …** (button below the book selection). Its book data (.sdr) is searched next to the book, on the connected e-reader and in the backup, so font size and margins are those of the e-reader. From the library: right-click on a book > **Open in KOReader workbench**.

**How it works**
KOReader starts without a window (SDL offscreen) at the full resolution of the device ([[vorschau_bildschirm]]); the picture is fitted into the area. Starting takes about a second, every further picture a tenth of a second. Changing the view or the book restarts it; **Restart** does it by hand. Bookbench stops it when closing; if Bookbench crashes, it stops by itself after 30 seconds.

It works on a throw-away copy of the profile (folder vorschau/werkbank), new at every start: reading position, history and settings of the profile stay untouched. Only the plugins Bookends and Bookshelf are loaded - other plugins can lay a full screen over everything. The built-in plugins of KOReader are there as always.

**Open in KOReader** (toolbar) starts the full KOReader in a window as before, for trying out menus: [[vorschau_starten]].
""")),
    ("vorschau", "vorschau_lesen", N_("Font and margins"), N_("""
Below KOReader, **Font and margins** holds KOReader's own general reading settings - what "Set as default" in KOReader's reading menu (the bottom menu while reading) stores in settings.reader.lua. The page appears as soon as there is a profile ([[vorschau_profil]]).

**Font**: the font (the family names of the fonts in the profile and in the desktop KOReader; you can also type a name), size, weight, line spacing, word spacing (scaling and reduction), word expansion, kerning, hinting, contrast (gamma), and whether the book's embedded fonts and style are used.
**Margins**: left and right, top, bottom, and whether top and bottom stay the same. In KOReader's units. The margins of Bookends are on the Bookends page ([[vorschau_bookends]]).

Empty fields use KOReader's defaults. Changes are a draft until **Save to profile**; KOReader reads these values when it opens a book, so the workbench restarts after a change (about a second) and switches to the reading page.

**Values of the book shown**
KOReader stores font and margins in the book data (.sdr) of every book it has opened once - all of them, when the book is closed. There they win over the general values, which therefore only apply to books never opened before. The section shows which values the book in the workbench brings along.
**Ignore the book's own values in the workbench** removes them from the copy of the book data in the workbench, so the general values show. The book data of the book itself stays untouched. The sample text never has book data.
""")),
    ("vorschau", "vorschau_sperrbildschirm", N_("Sleep screen"), N_("""
Below KOReader, **Sleep screen** holds KOReader's sleep screen options (Screen > Sleep screen in KOReader's menu, stored in settings.reader.lua). The page appears as soon as there is a profile ([[vorschau_profil]]).

While the page is open, the workbench shows the sleep screen as the e-reader would when it goes to sleep, without putting KOReader to sleep. **Show again** brings it back (a click into the picture can close it, like a tap on the e-reader); **Back to the page** closes it. Leaving the page closes it as well. KOReader reads these values when it starts, so the workbench restarts after a change (about a second).

**Wallpaper**: cover of the book, a chosen image or book cover, a random image from a folder, reading progress, book status or leave the screen as it is - and for images: border fill, stretch (optionally up to a limit), crop, rotate for best fit, images in order instead of random.
Paths are the ones on the e-reader (on a Kobo /mnt/onboard/…). **Choose …** takes a file or folder on the connected e-reader. Anything from elsewhere is copied into the profile (folder koreader/screensaver; for a folder only the images directly in it) and goes to the e-reader with **To the e-reader …** ([[vorschau_rueckweg]]). Images elsewhere on the e-reader (outside the KOReader folder) only show in the workbench while it is connected.

**Ignore the book cover**: no cover for books on hold, for finished books, or when the e-reader is locked in the file browser (only with the wallpaper "cover of the book").

**Message**: show a message, its text (empty = KOReader's "Sleeping"), the shape (box or banner across the screen), its height (0 bottom, 50 middle, 100 top), opacity, and the background fill when the screen is left as it is. **Insert** adds placeholders such as %T title, %A author, %S series, %p percent read, %C chapter title, %P chapter percent, %b battery. The placeholders and the shape/height/opacity exist since KOReader 2025.10.

**After waking up**: whether the sleep screen stays after waking (seconds, until a tap, until the "Exit sleep screen" gesture), the message for the gesture, and whether reboot/power-off messages are hidden.

**Picture next to the message** (with a picture and a message): KOReader lays the message over the picture. Bookbench's patch 2-bookbench-screensaver moves the picture into the free space next to the message instead, so nothing of the cover is hidden ([[bookbench_patches]]). **Add patch** copies it into the profile; with **To the e-reader …** it goes onto the e-reader like any patch. **Keep the picture clear of the message** switches it on and off (on by default once the patch is there); **Keep the picture in the middle** keeps the same gap above and below (smaller picture) instead of using the larger free space. If there is too little room (message in the middle with "middle"), KOReader draws as usual. Without the patch in the profile the two switches are hidden.

Fields that do nothing with the current choice are hidden (KOReader's menu greys them out); **Ignore the book cover** only appears with the book cover as wallpaper. Changes are a draft until **Save to profile**.
""")),
    ("vorschau", "vorschau_bookends", N_("Bookends settings"), N_("""
If the profile contains the plugin **Bookends**, the sidebar shows **Bookends** below KOReader. Its settings page sits in the left column; the picture stays on the right and shows every change after a short pause (a tenth of a second, KOReader keeps running). The workbench switches to the reading page for this.

At the top: the preset shown and **Bookends switched on**. Below them the page has three tabs: **Lines**, **Progress bars** and **Preset** (managing presets, colours, general values). A tab with unsaved changes has a red ●. Within a tab, a click on a bold heading folds a section away or opens it. Bookbench remembers the tab and which sections are open.

**Draft and profile**
- Changes are a draft at first: they only show in the picture. The red line says so.
- **Save to profile** (toolbar) writes the preset and the switch into the KOReader profile; **Discard** goes back to what is in the profile.
- **To the e-reader …** (toolbar) writes the saved changes to the e-reader: [[vorschau_rueckweg]].
- **From the e-reader** and **From backup** replace the profile; if Bookbench has changed something in it, it asks first.

**Presets** (tab Preset)
- Bookends keeps everything you see in presets (one file each). The **active** preset is the one Bookends uses on the e-reader; another one can be shown and edited, the picture then shows that one. **Make active** marks it, saving makes it active in the profile.
- **New**, **Duplicate**, **Delete**. Name and description are what Bookends shows in its preset manager.

**Lines**
- Six positions (top and bottom, each left, centre, right), shown as a small page that grows with the column: a click on one shows its lines below (the button shows the first line, +n for more lines, – for an empty position). One line per row. Tokens such as %title, %chap_title or %page_num are filled in by Bookends; **Insert token** lists those of the installed Bookends version, sorted like in Bookends.
- Below the text field: **Insert token**, **Special characters**, then **B**, **I**, **U** and **Colour …**, which put tags around the selected text of the line you used last (without a selection an empty pair at the cursor): [b]bold[/b], [i]italic[/i], [u]underlined[/u], [c=#RRGGBB]…[/c] for a colour of your choice; **Condition …** and **Examples** see below. That is how a part of a line gets its own colour; the colour of all lines is set on the tab Preset.
- **Special characters** is a menu with Bookends' symbols (battery, book, arrows, blocks, separators …), in groups as in Bookends. A click inserts at the cursor of the line you used last; "dynamic" symbols insert their token (%batt_icon changes with the battery). The symbols come from KOReader's symbol font (nerdfonts/symbols.ttf); Bookbench shows them in the lines as small pictures and takes the font from the profile (fonts of the e-reader) or from the desktop KOReader.
- **Extra top/bottom margin** (and **extra left/right margin** for the corners) moves only this position away from the edge, in pixels - not the whole header or footer. Bookends calls it the same.
- Click into a line (section **Selected line**) to set its **style** (bold, italic), **size** (empty = the general size), **font**, **capitals** and **move line**: ← → and ↑ ↓ in pixels, negative = left or up, **Back to 0** sets both to 0. Inserting or deleting lines keeps the settings with their line.
- **Font**: "Default" is Bookends' general font. Then the font families (UI font, serif, sans-serif …; in brackets the font KOReader takes for them, set in KOReader under the font menu), then one entry per font family of the profile - the fonts of the e-reader. Bookbench stores the path on the e-reader, as Bookends does; in the workbench it uses the copy in the profile. A font from another e-reader that is not in the profile shows with ⚠.
- **Show on**: all pages, or only odd or even pages (for example page numbers on the outer side).
- **Bar in this line**: the token %bar draws a progress bar inside the line. **Insert bar** adds it, **Remove bar** takes it out again. Only for a line with a bar the bar fields appear: chapter or book, chapter ticks (book only), style, fill direction, thickness and unread thickness in pixels (empty thickness = as high as the text), then colours and markers as for the progress bars (below).
- **Conditions in this line**: Bookends shows a part of a line only under a condition, written into the text as [if:condition]then[else]otherwise[/if] - for example [if:batt<20]LOW %batt_icon[/if] or [if:page=odd]%title[else]%chap_title[/if]. The list shows the conditions of the selected line (nested ones below their outer one; the one at the cursor is selected).
- **New …** (or **Condition …** below the text field) opens a window: one or more parts, each with **not**, a field from Bookends' list (battery, Wi-Fi, page odd/even, book %, time, weekday, series …; **Other field …** for anything else, such as calibre{mood}), a comparison (=, ≠, <, >, ≤, ≥ or "has a value") and a value; joined by **and** or **or**. Below: the finished condition, the **then** text and optionally an **otherwise** text. Selected text of the line becomes the then text.
- **Edit …** (or double-click) opens the same window for the selected condition. Conditions with brackets or a mix of and/or are edited as text (**Edit as text**). **Dissolve** removes a condition and keeps its then text.
- **Examples** (below the text field) inserts Bookends' ready-made lines (Kindle-style time left, battery bars, weekend …).

**Progress bars**
Up to eight bars across the page, independent of the lines. Choose a bar in the list (✓ = switched on, with its edge), then **Switched on**; only a switched-on bar shows its fields: chapter or book, chapter ticks, style, fill direction, **Edge** (top, bottom, left, right), thickness (diameter for round bars) and unread thickness, distance from the edge and the margins at both ends. A bar set to "Position relative to line text" on the e-reader shows its distance from the line text instead; switching that on or off stays on the e-reader.
- **Own colours and ticks**: switched off, Bookends takes the colours of the style. Switched on: colour of the read and unread part, chapter ticks, border and ticks on the read part (click a field: choose a colour, back to the default, or transparent), whether the tick colour is inverted on the read part, tick height (%), tick width (× the normal width) and border thickness.
- **Markers**: a small mark on the bar at a reading position - start of the reading session, where the book was opened, bookmarks, or today's start. One on top, one below; for each the style (chevron or solid), size (%), offset (px) and colour.

**Colours** (tab Preset)
Text colour (default = the colour of the book text), symbol colour (default = like the text) and the background behind the top and bottom lines (default = none) - for all lines of the preset. On a black-and-white screen Bookends shows colours as grey. If the e-reader of the profile has no colour screen (model table, or the device chosen under View), every colour field - here, for bars, markers and the Grey … button below the text field - asks for a grey in % black instead, as Bookends' own menu does there, and colours set elsewhere show as the grey the e-reader will display.

**General** (tab Preset)
Font size and scale, the four margins, the gap before texts overlap and what is shortened first. Empty fields use Bookends' defaults.

Bookends is a plugin by AndyHazz (github.com/AndyHazz/bookends.koplugin); Bookbench only reads and writes its files. Newer Bookends versions can change the format; unknown parts stay as they are.
""")),
    ("vorschau", "vorschau_bookshelf", N_("Bookshelf settings"), N_("""
If the profile contains the plugin **Bookshelf**, the sidebar shows **Bookshelf** below KOReader. The workbench switches to the start screen for this.

Bookshelf cannot reload its settings while KOReader runs. After a change, the workbench therefore restarts after a short pause (about a second) and then shows the new start screen.

**Draft and profile** work as for Bookends ([[vorschau_bookends]]): first only in the picture, **Save to profile** keeps them, **Discard** goes back.

The page has five tabs: **Appearance** (theme, wallpaper, plank, decoration, colours), **Home** (top panel and its modules), **Navigation** (start menu, shelves, footer and buttons), **Layout** (columns and rows, font sizes, covers and spines, display) and **All** (all keys in the file). A tab with unsaved changes has a red ●. Within a tab, a click on a bold heading folds a section away or opens it. Bookbench remembers the tab and which sections are open.

**Theme**
- **Default theme**: the theme every shelf wears unless it has its own. **Custom theme** is your own look (wallpaper, plank, colours below), **Plain** Bookshelf's plain look, and every theme pack in the profile. A theme is a layer over the custom theme: it replaces only the parts it brings.
- **Light or dark**: automatic (like KOReader's night mode) or fixed.
- **Theme per shelf**: each shelf can wear its own theme or follow the default.
- Theme packs are folders in settings/bookshelf/ornaments with a theme/theme.json. New ones come from Bookshelf's theme library on the e-reader; take the profile again afterwards.
- **Add the Grimdark theme** copies Bookbench's own theme pack into the profile and chooses it as the default theme: a wall of soot-black stone, an iron-bound plank with chains hanging below and stone brackets at its ends, colours to match (parchment text, brass, dark red), and four ornaments - candles, a skull on tomes, an hourglass and a wax seal with a parchment strip that hangs from the shelf above. All drawn by code for Bookbench and readable in greyscale. Like wallpapers and ornaments it gets to the e-reader with **To the e-reader …**. Pressed again (**Update the Grimdark theme**), it replaces the pack with the one of this Bookbench version.

**Wallpaper, plank, colours** (of the custom theme)
- **Wallpaper**: a picture from settings/bookshelf/wallpapers, a second one for full screen shelves, how strongly the panels over it are shaded, transparent buttons, blur under the panels, inverting in night mode. **Add picture …** copies a picture into the profile at once.
- **Plank**: oak, colour only, or a plank from a theme pack.
- **Colours**: day and night colour for each part (text, progress bar, plank, menu bar …). Click a field to choose; "-" is the default, ✕ resets day and night. Grey is stored as Bookshelf does (as a grey level). Without a colour screen on the profile's e-reader a click asks for a grey in % black, and colours show as the grey the e-reader will display.

**Decoration (ornaments)**
- **How often per shelf**: none, rarely, often (default), always. Ornaments only appear on spine shelves.
- The list shows all ornaments of the profile (loose files and packs); a double-click switches a piece or a whole pack off and on.

**Top panel**
- **Shows**: the current book (hero card) or Bookshelf's modules (clock, quote …). Arranging the modules stays in Bookshelf.
- **Lines of the hero card**: status line, rating, title, author, metadata, description, tags, progress (✓ = shown). For each: **Shown**, the text with tokens (**Insert token** lists Bookshelf's tokens, without [b] and [i]: Bookshelf ignores them in the hero card, bold and italic are set for the whole line), size, alignment, **font** (Bookshelf's own fonts Inter ExtraBold, Caveat, Roboto Condensed or a font of the profile; Default = Bookshelf's UI font), bold, **italic** (takes the italic file of the font; greyed out when the font has none - Caveat never, Inter ExtraBold only with Inter-ExtraBoldItalic.ttf in the fonts folder), capitals; **Default** goes back to Bookshelf's default for that line. [if:token]…[/if] shows a part only if the token has a value; an empty text leaves the line out.
- Rating and tags are buttons, not text: only on/off, size and alignment; for tags also which kinds (authors, series, collections, genres, folder) and how many rows.
- **Subtitle** puts the book's subtitle into the line ([if:subtitle]%subtitle[/if]; in the metadata line instead of the series). It needs the patch 2-bookbench-subtitle in the profile and on the e-reader ([[bookbench_patches]]).

**Modules in the top panel**
- The modules shown when the top panel is set to modules, with their position: page, column and row of the top-left cell, width and height in grid cells - or **Place automatically**. The panel has 1 or 2 rows and 2 to 8 columns depending on the screen; Bookshelf moves a module that does not fit or overlaps another.
- **Add** offers Bookshelf's modules (clock, quote, weather …). Three ask for a choice in a submenu: **Action** (one of Bookshelf's standard actions: reading calendar, Wi-Fi, night mode, sleep …), **Shelf** (a shelf with books, not a stack) and **Ornament** (a piece from the profile). **Choice** changes it for the selected module; the list shows it after the module's name. **Up**/**Down** change the order, **Remove** takes one out.

**Start menu**
- The entries of Bookshelf's start menu as a tree: entries, modules (▣), dividers and folders (one level deep, as in Bookshelf).
- **Add**: a folder, a divider, a module, or one of Bookshelf's standard entries (reading calendar, Wi-Fi, night mode, sleep …; the name is stored in Bookbench's language). It goes behind the selected entry.
- **Up**/**Down** within its level, **Folder** moves an entry into a folder or out of it, **Rename …** (or double-click), **Remove**. Other actions and the icons are set in Bookshelf's start menu editor.

**Shelves**
- The shelves above the books: ☑ shown, ☐ hidden (double-click or **On/off**; one stays shown), order, name, and how a shelf is shown (covers, list, spines, automatic).
- **Add > New shelf …** makes a shelf: the source (whole library, recently read, latest added, favourites, your own collection, a folder of the e-reader - as folders or flattened -, a stack for each series, author, genre … or a shelf of shelves), the name (follows the source until you change it) and how it is shown. Sorting starts as Bookshelf sets it for a new shelf; sorting and filters are changed in Bookshelf. **Add** also brings back a standard shelf that was removed (home, recent, series …).
- As long as Bookshelf has not written modules, start menu or shelves into its file, it uses its defaults: Bookbench shows these (with a note) and writes them with the first change, with the names in Bookbench's language - as Bookshelf does in its own.

**More settings**
- A selection of settings that change the look (footer and buttons on the tab Navigation; columns and rows, font sizes, covers and spines, display on the tab Layout), with Bookshelf's defaults where the file has no value.
- **All** (all keys in the file): everything in settings/bookshelf/settings.lua, also what is not on the other tabs. Double-click (or **Change …**) changes a simple value (number, text, on/off) in its type. Tables - shelves, modules, the start menu - can only be changed in Bookshelf itself or on the other tabs (colours, theme and ornaments per shelf, the hero card, modules, start menu, shelves). **Default** removes the key, then Bookshelf's default applies. Changed keys have a ●.
- Values Bookshelf writes by itself while running (current shelf and page, version notes) are not listed.

Bookshelf is a plugin by AndyHazz (github.com/AndyHazz/bookshelf.koplugin); Bookbench only reads and writes its settings file.
""")),
    ("vorschau", "vorschau_profil", N_("Profile"), N_("""
The KOReader workbench runs in its own profile (the KOReader profile) in the settings folder (subfolder vorschau, [[dateien]]). A normal KOReader installation on the computer stays untouched.

- **From the e-reader** rebuilds the profile from the connected e-reader: settings.reader.lua, folder settings (with the Bookends presets), styletweaks, patches, the plugins you installed (the built-in ones come with the desktop KOReader) and the fonts from KOReader's fonts folder and from the font folder of the device ([[kobo_geraete]]).
- **From backup** takes settings, settings folder, styletweaks and patches from the backup selected in the E-reader area, otherwise from the newest ([[kobo_sicherungen]]). Plugins and fonts are in no backup; they stay as they are. So you have to take the profile from the e-reader at least once.
- When taking a profile and before every start, these are removed from the settings: **screen_dpi** (it would override the screen size of the workbench), plugin paths and the last files/folders on the e-reader. In the profile, book data is always next to the book.
""")),
    ("vorschau", "vorschau_rueckweg", N_("To the e-reader"), N_("""
**To the e-reader …** (toolbar) writes what you changed in the KOReader profile to the connected e-reader - the way back after Bookends, Bookshelf, font and margins, patches.

**What is offered**
- When the profile is taken from the e-reader (or from a backup), Bookbench notes the state of the files it compares (folder vorschau/basis). Offered is what changed in the profile since then: Bookends presets and bookends.lua, Bookshelf's settings, wallpapers and ornaments, patches (also switched off = renamed, added, deleted), style tweaks, and KOReader's settings (settings.reader.lua) key by key.
- ⚠ **Conflict**: the same file or key was changed on the e-reader too since the profile was taken. Not preselected - transferring it replaces the e-reader's change.
- What changed only on the e-reader (KOReader writes all the time: positions, statistics) is left alone. Databases (statistics, cover cache) are never transferred.
- Device-specific settings are never offered: screen DPI, paths and last files, frontlight, Wi-Fi, migration notes and the like. **Never offer** hides further settings for good (it only applies to keys, not files).
- A profile taken by an older version may have no noted state: then profile and e-reader are compared directly, and only areas Bookbench has changed are preselected. Take the profile again to get the exact comparison.

**Transferring**
- Tick what should go (click the box, Space, **On/off**, **All**, **None**, **Suggestion**) and **Transfer**. Before writing, the KOReader settings of the e-reader are backed up (E-reader area, reason "before writing from the KOReader profile").
- Settings are written key by key into the e-reader's settings.reader.lua; everything else in it stays.
- Unsaved drafts on the workbench pages are asked about first.
- Afterwards eject the e-reader; KOReader reads the changes at its next start. If KOReader is running on the e-reader while you transfer (rare over USB), it may overwrite settings.reader.lua when it closes.
""")),
    ("vorschau", "vorschau_starten", N_("Starting and output"), N_("""
**Open in KOReader** (toolbar, always the first button)
- Starts the full desktop KOReader in a window, with menus and all plugins of the profile - for trying things out. The workbench keeps running beside it ([[vorschau_werkbank]]).
- It shows what the workbench shows: the reading page with the selected book, or the start screen (with sample books or the opened library, the selected book as the one read last).
- It works on its own throw-away copy of the profile (vorschau/fenster), with the drafts of the workbench pages.
- **Changes from KOReader**: when the window is closed, Bookbench shows what you changed in KOReader's menus - KOReader settings key by key, Bookends presets and switches, Bookshelf, patches, style tweaks, sleep screen images - and you choose what goes into the profile (like **To the e-reader …**, with **Never offer** for keys you never want). Values KOReader and the plugins write by themselves (positions, caches, window size, Bookshelf's own state) are left out. ⚠ = changed in the profile too since the window was opened - not preselected. Later: KOReader > **Changes from the KOReader window …**, until KOReader is opened again. From the profile, **To the e-reader …** brings the changes to the e-reader.
- The selected book (the sample text too) is copied with its book data (.sdr) into that copy and opened there. KOReader writes to the book data while reading; that way the original stays untouched, on the e-reader too.
- Book data is searched: next to the book, on the connected e-reader (same file name), in the backup. Without book data the general settings apply, so font size and margins may differ.
- **Other file …** (below the book selection) shows a book that is not in the opened library.

**KOReader output**
Under **Profile, device and output** (click to unfold) is what KOReader reports at start and while running: the workbench's output (vorschau/werkbank/koreader.log), after **Open in KOReader** that of the window (vorschau/fenster/koreader.log). After it closes, the status bar gives the number of warnings and errors, for example a patch that does not run on the computer because it needs something specific to the e-reader.
""")),
    ("vorschau", "vorschau_bildschirm", N_("Screen and device"), N_("""
The workbench and the window copy the screen of a device: size in pixels, pixel density, colour or black and white (black and white switches off the colours in KOReader, as on the device). The workbench always uses the full size. Which device it is stands under **Profile, device and output**:
- **Automatic** (default): the device the profile was taken from (From the e-reader, or the device noted in the backup), otherwise the connected e-reader, otherwise the Libra Colour - then with a ⚠.
- Kindle and PocketBook note no model on the drive; Bookbench reads it, and the screen size, from KOReader's log (crash.log) there - once KOReader has run on the device. Before that automatic falls back to the Libra Colour; choose the model or **Own size** then.
- **Settings > KOReader**: a fixed Kobo, tolino, Kindle or PocketBook model (PocketBook models whose screen size is not known only through automatic), or **Own size** for other e-readers with KOReader (pixels in portrait format and ppi from the data sheet) - [[einst_vorschau]].

For **Open in KOReader** (window) the size is chosen there: a Libra Colour has 1264 × 1680 pixels at 300 dpi; hardly any screen is that tall.
- **Fitted to the screen** takes the height of the screen and lowers the DPI to match; KOReader sizes fonts and spacing by the DPI, so the page looks the same, only coarser.
- **Half size**: half the pixels and half the DPI.
- **Full size** is pixel-exact, but the window then goes beyond the screen.
A screenshot from KOReader (menu or gesture) always has the full resolution of the window.
""")),
    ("", "speichern", N_("Saving and backups"), N_("""
**Save** (Ctrl+S) writes all applied changes (yellow) of all books: chapter names and levels, blurbs, series, covers. Changes that were not applied (red) are not saved.

Quitting while Bookbench is still writing (sync, restoring, adding books) asks first: it would stop in the middle.

**Backups**
- Before saving, every affected file is copied to the backup folder: **<name>_YYYYMMDD_HHMMSS_<id>.epub**. The id stands for the folder the book is in, so books with the same file name do not push each other's backups out. The newest backups of each book are kept ([[einst_speichern]]).
- Do not put the backup folder on the e-reader: otherwise KOReader shows the backups as books. The default is a folder in the user directory.
- To go back: copy the backup over the book (rename it back to the original name).

**What is written**
- Only the files inside the EPUB that changed (nav.xhtml, toc.ncx, content.opf, the cover image); everything else is copied unchanged. The file "mimetype" stays first and uncompressed, as the EPUB rules require.
- Saving goes to a temporary file first and replaces the book only when that worked.

After saving, KOReader only shows new metadata after re-reading the book information (Cover browser > Extract and cache book information).
""")),
    ("", "einstellungen", N_("Settings"), N_("""
File > **Settings …** opens the settings. The tree on the left has groups with pages below them; a group page shows what its pages are for. **Help** (or F1) in the dialog opens the chapter of the page shown here.

**OK** saves, **Cancel** forgets the changes. Most settings apply at once, the language too (without a restart); chapter settings after reloading (F5).

All settings are in **einstellungen.json** in the settings folder ([[dateien]]). Export, import and resetting: [[einst_erweitert]].

**Pages**
- General: [[einst_darstellung]], [[einst_oberflaeche]], [[einst_start]]
- [[einst_speichern]]
- Books: [[einst_bibliothek]], [[einst_cleaner]], [[einst_kapitel]], [[einst_klappentexte]] ([[einst_klappentexte_profile]]), [[einst_cover]] ([[einst_cover_nachschlagen]]), [[einst_metadaten]]
- [[einst_kobo]], [[einst_vorschau]]
- [[einst_online]]
- [[einst_erweitert]]

Options that only matter with another setting (e.g. the tooltip delay, the Claude model) only appear when that setting is on.

**Gear**: areas with settings of their own (Library, Table of contents, Metadata, E-reader, KOReader, Extensions) have a gear at the right end of their toolbar, the info panel one at its top right. It opens the matching page directly.

**New after an update**: settings that came with an update get a coloured frame, their page a dot in the tree (and the pages above it) and a short note at the top on what is new. Once you have looked at a page, it is no longer highlighted the next time. Can be switched off: [[einst_oberflaeche]].
""")),
    ("einstellungen", "einst_darstellung", N_("Language and theme"), N_("""
**Language** (default: automatic)
- Automatic: German if the system language is German, otherwise English (Windows: language of the interface; Linux: LANGUAGE, LC_ALL, LC_MESSAGES, LANG).
- The change applies at once, without a restart: folder, area, selected book, unsaved changes and window stay.

**Theme** (default: like the system)
- Light and dark use the colours of the Keller design guide (Qt style Fusion).
- Grimdark: a dark theme of its own - soot-black stone, parchment for the text, brass for highlights and the selection, red only for warnings. Headings use Cinzel, a font after Roman inscriptions that comes with Bookbench (SIL Open Font License, see THIRD_PARTY_LICENSES.txt). Pictograms and their colours are those of the dark theme, only the blue ones (information) are verdigris green. Also under View. **Seal with the oath in the sidebar** (default: on, only with Grimdark): a wax seal with the Bookbench sign and a parchment strip with a librarian's oath in Latin right below the areas, if there is room; hovering over it shows the translation.
- Like the system: style and colours of the desktop, checked at start. On KDE with the system's PySide6 (Arch: pyside6) that is Breeze, as in the other KDE programs; with PySide6 from pip it is Fusion with the colours of the system.
""")),
    ("einstellungen", "einst_oberflaeche", N_("Interface"), N_("""
- **Status strip next to the lists** (default: on): coloured dots and pictograms ([[status]]).
- **Show tooltips** (default: on) and **Delay** (default: 600 ms): explanations when the mouse stays over a button.
- **Show cover in Table of contents** (default: on) and **Height** (default: 96 px): the small cover next to the book title; a click shows it large.
- **Double-click on a book opens it in** (default: Table of contents): Table of contents, Metadata, the KOReader area (the book is selected there) or the KOReader window (selects it in the KOReader area and starts the desktop KOReader). A right-click on a book in the library offers all of them.
- **Highlight new settings** (default: on, under After updates): after an update new settings get a coloured frame, their pages a dot and a note on what is new, until you have looked at the page ([[einstellungen]]).
- **Sidebar expanded** (default: on): with names and counters, or only symbols. Ctrl+B switches at any time; the last state is remembered.

Which pictograms are shown where: [[einst_marken]].
""")),
    ("einst_oberflaeche", "einst_marken", N_("Status symbols"), N_("""
One row per pictogram ([[status]]), grouped by area (Books, Table of contents, Metadata, Book series, sidebar only), one column per place:
- **Sidebar**: the pictograms with numbers next to the areas.
- **Book lists**: the narrow lists in Table of contents and Metadata, and the list of Book series.
- **Library**: the column Status in the library.

Default: everything on. A switched-off pictogram is only hidden; the filters (e.g. No cover) and sorting by status still count it. The coloured dot for changed, applied and saved is not affected; the whole strip next to the lists can be switched off under [[einst_oberflaeche]]. **All on** and **All off** set every box.

Dictionary, e-reader and "connected" only exist in the sidebar; gaps in a series only in the sidebar and in Book series.
""")),
    ("einstellungen", "einst_start", N_("Startup"), N_("""
- **Open the last folder** (default: on): the books folder that was open when the program was last closed, if it still exists - for the e-reader only when it is connected. Off: the program starts empty; File > Recently opened still has the folders.
- **Area at start** (default: Library): always the library, or the area that was shown last.

A folder given on the command line (start.py <folder>) is always opened.
""")),
    ("einstellungen", "einst_updates", N_("Updates"), N_("""
**This copy** says how Bookbench was installed: with the Windows setup, with install.sh or not at all (source code, e.g. a git clone). Only installed copies can update themselves ([[updates]]). **Check now** looks right away, with the values on this page (also before OK).

**Automatic check** (default: at start, at most once a day): off, at every start, at most once a day or once a week. It runs a few seconds after the start in the background. Only a newer version opens a window; without network there is only a note in the status line. Source code copies never check automatically.

**Skipped version**: shown when a version was skipped in the update window. **Show again** brings its window back at the next check.

**Include pre-releases** (default: off): also releases marked as pre-release on GitHub.

The releases come from github.com/kepfle-git/Bookbench; that is fixed in the program. Without signing in GitHub allows 60 requests per hour per internet connection, far more than the check needs - unless the catalog or update checks of [[erweiterungen]] used them up. Your own GitHub token (Settings > Online services) raises it to 5,000; it is only sent to api.github.com. If GitHub refuses anyway, download the setup from the releases page in the browser.
""")),
    ("einstellungen", "einst_speichern", N_("Saving and backups"), N_("""
- **Backup folder** (default: Bookbench Backups in the user folder): books are copied here before each save ([[speichern]]). The E-reader area uses its subfolder KOReader, the dictionary its subfolder Wörterbücher. Not on the e-reader.
- **Backups per book** (default: 5): the newest ones are kept, older ones are deleted when saving.
- **Save also applies changes not yet applied** (default: on): Ctrl+S first applies the red books (chapters, metadata, blurbs) and saves them too. Off: only applied (yellow) books are saved, red ones wait.
- **Backups of the KOReader settings** (default: 10): backups made in the E-reader area; this many stay in the subfolder KOReader, including the backup before each restore ([[kobo_sicherungen]]).
""")),
    ("einstellungen", "einst_bibliothek", N_("Library and import"), N_("""
**Folder scheme**
- **This library**: only when a library on this computer is open. Where Add books puts new books ([[bibliothek_ordnerschema]]). **Detect from the books** looks for the scheme most books follow; the line below shows an example with a book of the library, or what is wrong with the scheme. Saved in the library folder (.bookbench/library.json).
- **Default for new libraries** (default: {author_sort}/[{series}/][{series_index:2} - ]{title}, like Calibre): used when a library has no scheme of its own and none can be detected. **Reset to Calibre-like default** puts it back.

**Converted books** (only with a library on this computer, since 3.3)
- **Folder for the originals** (default: Originale): where Add books keeps the AZW3/AZW/MOBI files it converted to EPUB, inside the library and under the same path as the EPUB ([[bibliothek_hinzufuegen]]). Saved in library.json like the scheme; a changed name moves the existing folder.

**Reading cache**
- **Remember read books** (default: on): Bookbench remembers what it read from each book (table of contents, metadata, cover size) together with size and date of the file, and only reads changed files again. KOReader's book data (.sdr) counts too. Stored per library in the settings folder (einlese-cache), not in the library folder.
- **Empty reading cache**: the next opening reads all books again.
""")),
    ("einst_bibliothek", "einst_infopanel", N_("Info panel"), N_("""
What the info panel next to the library shows ([[bibliothek_infopanel]]).

- **Show the info panel next to the library** (default: on).
- **Blocks**, from top to bottom: **Cover** (height), **Text line** (template, size, bold, italic, alignment, colour), **Blurb** (all of it or at most n lines, the rest in the tooltip), **Status symbols** (as in the status column), **Separator**. Drag to change the order, the tick shows or hides a block, **Add** puts a new one below the selected block, **Default** brings back the blocks Bookbench comes with.
- **Preview** on the right with the book selected in the library.

**Templates** (several layouts)
- **Template** at the top chooses which one you are editing; **New …** starts one with the default blocks, **More** copies, renames or deletes it. The first one is the **default template**.
- **Use automatically if**: a condition as in the text lines, e.g. series="The Horus Heresy", format=PDF or status=complete (**Condition …** opens the condition window). In **Automatic** mode the panel uses the first template whose condition applies to the selected book, otherwise the default template. ▲ ▼ change the order (= the order in which the conditions are checked; whatever is at the top is the default). Below the field: whether the condition applies to the book selected in the library.
- In the panel itself the list at the top switches between **Automatic** (shows which template is in use) and a fixed template; it only appears when there is more than one.

**Templates of text lines** (like in Bookends and Bookshelf)
- Placeholders: %title, %subtitle, %author (first author), %authors, %authors_short, %series (also %series_name), %series_num, %series_end (last number of an omnibus), %publisher, %date, %year, %language, %isbn, %tags, %description (blurb as one line), %status (unread, 53 %, finished …), %book_pct, %last_read, %finished, %read_time, %pages, %rating, %highlights, %chapters, %cover_size, %file, %format, %size. **Placeholder** below the field lists them all, **B** and **I** set bold and italic.
- Own fields (Settings > Metadata and Calibre) as %#name, e.g. %#subtitle. %subtitle is the own field that has "subtitle" or "Untertitel" in its name.
- **Conditions** work as in Bookends: [if:series]…[/if] only shows its part when the field is not empty; [else] for the other case; "not" turns it round: [if:not subtitle]. Comparisons with = ≠ < > ≤ ≥: [if:series_num>1], [if:language=en], [if:year>=2020]; numbers (and times like 22:00) compare as numbers, everything else as text, < > ≤ ≥ only with numbers. Several parts with and/or/not and brackets: [if:status=reading and book_pct>50]. @field compares with another field: [if:series_num=@series_end]. Text with spaces gets quotes: [if:author="Dan Abnett"]. They can be nested: [if:series]%series[if:series_num] #%series_num[/if][/if].
- What conditions compare is the raw value, not the text shown: %status as unread, reading, complete or abandoned (empty if unknown), %book_pct as a number 0-100, %read_time in minutes, %rating as the number of stars, %size in kilobytes, %pages, %highlights and %year as numbers.
- **Condition …** below the field (or **New …** under Conditions) opens the condition window of the KOReader workbench: one or more parts, each with not, field, comparison and value, joined with and or or; selected text of the line becomes the "then" text. The list **Conditions** shows the conditions of the line (nested ones below their outer one, the one at the cursor is selected); **Edit …** (or double-click) and **Dissolve** (removes the condition, keeps its "then" text) as in the Bookends editor ([[vorschau_bookends]]).
- [b]…[/b] bold and [i]…[/i] italic inside a line.
- A line that ends up empty (or only separators like · and -) is left out.
""")),
    ("einstellungen", "einst_cleaner", N_("Advert text"), N_("""
Patterns for Remove advert text ([[bibliothek_cleaner]]).

- One pattern per line, case does not matter (default: OceanofPDF.com).
- A line in **/slashes/** is a regular expression, e.g. /downloaded from \\S+/ for "Downloaded from" followed by any address.
- The line below shows how many patterns there are, or what is wrong with a regular expression. Invalid patterns are not saved.
- **Reset to default** puts back OceanofPDF.com.
""")),
    ("einstellungen", "einst_kapitel", N_("Chapters"), N_("""
- **Subtitle lines per chapter** (default: 1): how many lines below a chapter number make up the suggested name. Some books have three (e.g. place, time, person); with 3 all of them are joined with " / ".
- **Write entries in capitals normally** (default: off): THE SHIRE becomes The Shire, A LONG-EXPECTED PARTY becomes A Long-Expected Party. Small words (a, of, the …) stay lower case except at the start.

Both apply after reloading (F5), because the suggestions are made when reading the books. See also [[kapitel]].
""")),
    ("einstellungen", "einst_klappentexte", N_("Blurbs"), N_("""
The page shows the order of the sources ([[klappentexte_nachschlagen]]).

- **Ask Google Books and Open Library first** (default: on): free, no key. Off: every look-up goes to Claude straight away.
- The own Google Books key is under [[einst_online]].
- **Preferred language when looking up** (default: same as the book): another language looks for the blurb of an edition in that language, without the ISBN, for the free sources and for Claude's source profiles ([[klappentexte_nachschlagen]]). It is also the default language in the window Look up metadata ([[metadaten_nachschlagen]]). Blurbs already found or applied stay as they are.
- **Shortest blurb** (default: 80 characters): shorter texts from a source are not taken - often only a teaser line or "A novel".
- **Longest blurb** (default: 4000 characters): longer texts are not taken - usually a plot summary or a whole article.
The limits apply to all sources (free ones and Claude), not to text you enter yourself.
""")),
    ("einst_klappentexte", "einst_klappentexte_profile", N_("Source profiles"), N_("""
The list of profiles in the order in which they are checked. The first active one that fits a book is used; what the fields mean: [[klappentexte_profile]].

- **New …** puts a new profile at the top (otherwise the general web search would come first).
- **Edit …** (or double-click), **Delete**, **Up**, **Down**.
- **Defaults** puts the included profiles back; your own profiles are removed.
- "(off)" in front of "Applies to": the profile is switched off and skipped.

Changes count after OK. If a profile changes, Claude looks up again for its books; books it already found stay as they are.
""")),
    ("einstellungen", "einst_online", N_("Online services"), N_("""
Keys for the services Bookbench asks on the internet; both are stored in plain text in einstellungen.json ([[dateien]]) - keep that in mind when exporting the settings. What is sent where: [[kosten]].

**Google Books**
- **Own Google Books API key** (default: empty): for looking up blurbs and covers. Without a key Google Books often answers "quota exceeded", because everyone without a key shares one daily quota. An own key is free: in the Google Cloud Console create a project, enable the **Books API** and create an **API key** under Credentials. If Google rejects it, the look-up says so.

**Claude API** (blurbs from source profiles, dictionary entries)
- **API key**: from console.anthropic.com (account with credit). Empty: the environment variable ANTHROPIC_API_KEY is used. Model and cost estimate only appear with a key.
- **Model** (default: claude-haiku-5-5): choose from the list; Haiku is enough for looking things up and is the cheapest. **Load list** asks Anthropic with the API key for the models available right now (newest first). A name can also be typed in.
- **Estimated cost per book** (default: 0.015 $): only for the question before looking up all missing blurbs; the real cost depends on page length and searches.

Also needed: the package **anthropic** (pip install anthropic). What is sent: [[kosten]].
""")),
    ("einstellungen", "einst_cover", N_("Covers"), N_("""
**Inserting a new cover** ([[cover_bild]])
- **Shrink to at most this height** (default: 0 = never): your e-reader shows at most its screen height (e.g. 1680 px on a Libra Colour); larger images only make the file bigger. Images are never enlarged.
- **JPEG quality** (default: 90): only when an image is converted or shrunk; otherwise it is taken unchanged. 90 is barely distinguishable from the original; below 75 artefacts become visible.

**Marking**
- **Mark covers below this height** (default: 800 px, 0 = never): ⚠ in the Metadata area and its filter "Small cover".
""")),
    ("einst_cover", "einst_cover_nachschlagen", N_("Looking up covers"), N_("""
**Sources** (all free, no key needed; Google Books uses your own key if there is one, [[einst_online]]; [[kosten]])
- **Open Library** (default: on): often large scans, sometimes of another edition.
- **Google Books** (default: on): the publisher's image, usually smaller. Google's grey "image not available" is recognised and left out.
- **Apple Books** (default: on): Apple's book store (iTunes search), often the publisher's cover in a large size.

**Which images count**
- **Smallest height** (default: 300 px): smaller images are left out (preview thumbnails, placeholders).
- **At most this many to choose from** (default: 8): each image is downloaded, so more takes longer. Looking up all missing covers takes at most 3 per book and uses the largest.
""")),
    ("einstellungen", "einst_metadaten", N_("Metadata and Calibre"), N_("""
**Calibre**
- **Compare with Calibre** (default: on): Bookbench reads Calibre's metadata.calibre (root of the e-reader, or the opened folder and the folders above it) and shows its values: in [[metadaten_calibre]] for comparing, in the library and in Blurbs for taking over series and blurbs ([[bibliothek_calibre]]).
- Off: metadata.calibre is ignored and the Calibre buttons and menu entries disappear. Useful once Bookbench has replaced Calibre for you.
- Switching off applies at once, switching on after reloading (F5).
- The one-time import from a Calibre library (metadata.db) works independently of this setting: [[calibre_import]].

**Fields**
- **Publication date** (default: on): shows the field Published in the form (dc:date in the book) and lets the library show the column Published (hidden at first, View > Library columns).

**Own fields** ([[metadaten_felder]])
- The list holds one Calibre column per row: **lookup name** (as in Calibre, with #, e.g. #subtitle) and the **label** Bookbench shows. Default: none.
- Select a row to change it below, **Add / change** takes the two fields (an existing lookup name is changed, a new one added). **Delete**, **Up** and **Down** work on the selected row; the order is the order in the form.
- **From Calibre** adds all own columns found in the metadata.calibre of the opened folder, with Calibre's labels. Delete the ones you do not want.
""")),
    ("einstellungen", "einst_kobo", N_("E-reader"), N_("""
**Detection**
- **Look for the e-reader every** (default: 3 seconds): how often the program checks whether an e-reader is connected or unplugged ([[kobo]]).
- **When an e-reader is connected** (default: open its books, ask if another folder is open): or always ask, or do nothing ([[kobo]]). If the e-reader is linked with a library on this computer, "its books" means that library; it is compared with the e-reader afterwards ([[kobo_abgleich]]).
- **Sync with the linked library when it is connected** (default: only compare): or sync the safe things right away (new books, changed on one side, renamed; never deleted books or books changed on both sides), or do nothing ([[kobo_abgleich]]). With the safe things, saving (Ctrl+S) also syncs right away while the e-reader is connected.

**Copying dictionaries**
- **Copy dictionaries from (folder on the computer)**: where the dictionaries to copy are ([[kobo_woerterbuecher]]). Also set by Choose source in the E-reader area.

How many KOReader backups are kept: [[einst_speichern]].

**Ejecting**
- **Remind me to eject when quitting** (default: on): only if something was written to the e-reader in this session ([[kobo_auswerfen]]).
""")),
    ("einstellungen", "einst_vorschau", N_("KOReader"), N_("""
- **Desktop KOReader** (default: empty = search): only fill in if it is not found by itself ([[vorschau]]); on Windows the koreader.exe of the port. **flatpak** (Linux) always takes the Flatpak rocks.koreader.KOReader, also when KOReader is installed normally too ([[fehler]]).
- **Device shown** (default: automatic): automatic, any Kobo, tolino, Kindle or PocketBook model from the list (with size and ppi), or **Own size** with width, height (pixels in portrait format), ppi and colour screen for other e-readers with KOReader. See [[vorschau_bildschirm]].
""")),
    ("einstellungen", "einst_erweitert", N_("Advanced"), N_("""
**Files of the program**
- Shows where settings, chapter decisions and blurb cache are ([[dateien]]); **Open settings folder** opens it in the file manager.

**Blurb cache**
- Shows how many entries it has. **Empty …** deletes it: afterwards everything is looked up again, and Claude costs again.

**Export and import**
- **Export settings …** writes all settings to a JSON file, e.g. to take them to another computer. It contains the API key.
- **Import settings …** replaces the current settings with those from the file (unknown entries are ignored). The language too applies at once.

**Reset**
- **Reset all settings …** puts everything back to the defaults. Kept: opened folders, the list of dictionaries, window size, language and the API key.
""")),
    ("", "updates", N_("Installing and updating"), N_("""
**Installing**
- **Windows**: Bookbench_Setup_<version>.exe from the release page on GitHub. It installs for the current user without administrator rights (%LOCALAPPDATA%\\Programs\\Bookbench); as administrator "for all users" can be chosen. Start menu entry, desktop shortcut optional. Uninstall in the Windows settings under Apps; the settings in %APPDATA%\\Bookbench stay.
- **Linux**: download the source code of the release (or clone the repository) and run **./install.sh** in it. It copies the program to ~/.local/share/bookbench/programm, sets up a Python environment there (venv) with the optional packages, a command **bookbench** in ~/.local/bin and a menu entry. **./install.sh --uninstall** removes all that again; the settings in ~/.config/bookbench stay. Needs Python 3.9 or newer and Qt for Python (PySide6): if the system has it (Arch: sudo pacman -S pyside6), it is used - then Bookbench looks like the other KDE programs and uses the KDE file dialog; otherwise install.sh puts PySide6-Essentials into the Python environment with pip (Debian/Ubuntu: python3-venv needed).
- Without installing: **python start.py** in the program folder; the optional packages then come from pip (README).

**Updating**
- **Help > Check for updates …** looks for the newest release on GitHub ([[einst_updates]]). Installed copies also look by themselves at start.
- A newer version shows its changes (formatted like on GitHub, links open in the browser), with **Install now** for installed copies.
- **Install now** on Windows: downloads the setup, closes Bookbench, installs the new version over the old one and starts it again.
- **Install now** on Linux: downloads the new version, replaces the program folder and restarts Bookbench; the Python environment stays.
- On Linux an update only replaces the program files. If PySide6 is missing afterwards (older versions did not need it), Bookbench says so at the next start and offers to install it with pip (or: sudo pacman -S pyside6, then start again).
- Before closing Bookbench asks about unsaved changes and ejecting, like when quitting. Saying no keeps the download; Install now later uses it.
- The setup is checked against the file SHA256SUMS of the release; a damaged download is not installed.
- **Skip this version**: no more window for it at start; the manual check still shows it.
- A copy running from source code (git clone) is not replaced; update it with git pull.

The **desktop KOReader** for the KOReader area (on Windows the unofficial native port) is not part of the installation ([[vorschau]]).
""")),
    ("", "fehler", N_("Troubleshooting"), N_("""
**KOReader still shows the old chapter names, blurb or cover**
- KOReader keeps its own copy of the book information. Cover browser > long-press the book or menu > **Extract and cache book information** (or for the whole folder). The table of contents is read anew when the book is opened.

**JPEG covers are not shown**
- The package **Pillow** is missing: pip install pillow. Without it only PNG and GIF can be shown.

**"No API key" or nothing goes to Claude**
- Key under [[einst_online]] or the environment variable ANTHROPIC_API_KEY; package anthropic installed? Without a key only the free sources are asked.

**API error**
- The status bar shows Anthropic's message: no credit, wrong key, model name unknown, overloaded. The book does not count as tried and is looked up again next time.

**Google Books / Open Library: network error**
- Behind a proxy or offline nothing can be reached; the book is not marked as tried. Google sometimes limits requests without a key: try again later.

**The e-reader is not found**
- On the e-reader confirm the connection (KOReader: USB mass storage, or the device's own software: Connect).
- Newer Kindles and Android devices only connect via MTP, without a drive ([[kobo_geraete]]).
- Then wait a few seconds or E-reader menu > **Find e-reader**. Is the drive mounted (Linux: file manager)? If needed, open the books folder on the e-reader: then its root counts too.

**Restored settings are gone again**
- KOReader writes its settings when it closes. Eject first, then start KOReader - do not change anything in a KOReader that was already running.

**A chapter level cannot be changed**
- nav.xhtml and toc.ncx of this book have a different number of entries; the status bar names the reason ([[kapitel_ebenen]]).

**KOReader: window too large or patches fail**
- Choose "Fitted to the screen" ([[vorschau_bildschirm]]). Patches that need Kobo hardware fail on the computer; the output under **Profile, device and output** says which (workbench: vorschau/werkbank/koreader.log).

**KOReader: the workbench shows no picture**
- The line under ◀ ▶ says what KOReader reports. **Restart** tries again; a profile from the e-reader is needed ([[vorschau_profil]]). If KOReader itself does not start, the same causes as for the window apply (below).

**KOReader: KOReader closes at once ("device/kobo/device.lua" in the output)**
- The desktop KOReader takes the computer for an e-reader: up to at least version 2026.07 it recognizes the device by files such as /usr/bin/hwdetect (Arch/EndeavourOS: package hwdetect), /bin/kobo_config.sh or /proc/usid. KOReader alone does the same.
- Normally this does not happen in the KOReader area: Bookbench puts a start patch (1-bookbench-desktop.lua) into the profile that hides these files from KOReader. It does not count as one of your patches and never goes to the e-reader. It does not work if patches are switched off in KOReader; then Bookbench says so and which file it is.
- Way out: KOReader as Flatpak (flatpak install flathub rocks.koreader.KOReader), it does not see these files. Enter **flatpak** under Settings > KOReader > Desktop KOReader ([[einst_vorschau]]), so that it is taken even if KOReader is also installed normally. Or remove the file if nothing else needs it.

**Something else**
- The status bar always has the last message. Backups of all saved books are in the backup folder ([[speichern]]).
""")),
]


VERWEIS = re.compile(r"\[\[(\w+)\]\]")


def themen():
    """[(Elternthema, Kennung, Titel, Text)] in der eingestellten Sprache."""
    return [(e, k, _(t), _(x)) for e, k, t, x in THEMEN]


def titel():
    return {k: _(t) for __, k, t, __ in THEMEN}


def thema(bereich):
    """Kennung des Hilfethemas zu einem Bereich; sonst der Überblick."""
    return bereich if any(k == bereich for __, k, __, __ in THEMEN) else THEMEN[0][1]


def klartext(text, titel_von=None):
    """Text ohne Auszeichnung, Verweise als Titel (für die Suche)."""
    t = titel_von if titel_von is not None else titel()
    return VERWEIS.sub(lambda m: t.get(m.group(1), m.group(1)), text).replace("**", "")

# -*- coding: utf-8 -*-
"""
columns.py - Spalten einer Liste verstellbar machen und merken (seit 2.8-beta2; zuerst für die Erweiterungen).

  spalten_merken(app, baum, schluessel)
      Für einen QTreeWidget/QTreeView mit Kopfzeile: Spalten ziehen (Breite) und verschieben (Reihenfolge),
      Sortierung, Rechtsklick auf den Kopf = Spalten ein-/ausblenden und „Spalten zurücksetzen“. Der Zustand
      steht als QHeaderView.saveState() (hex) in app.e[schluessel] und wird beim nächsten Aufbau wiederhergestellt.
      Vorher gesetzte Breiten und Sortierung gelten als Standard.

Die Bibliothek merkt ihre Spalten seit 1.0.6 einzeln nach Kennung (area_library.py) - das bleibt so, weil dort
Spalten dazukommen können; hier reicht der Zustand des Kopfes am Stück: passt die Spaltenzahl nicht mehr
(neue Version mit anderer Spalte), lehnt restoreState ab und es gilt wieder der Standard.
"""
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtWidgets import QMenu

from bookbench.i18n import _


def spalten_merken(app, baum, schluessel):
    kopf = baum.header()
    kopf.setSectionsMovable(True)
    kopf.setFirstSectionMovable(False)
    standard = kopf.saveState()
    gemerkt = app.e.get(schluessel)
    if gemerkt:
        try:
            kopf.restoreState(QByteArray.fromHex(gemerkt.encode("ascii")))
        except (AttributeError, ValueError, UnicodeEncodeError):
            pass

    def sichern(*__):
        app.e[schluessel] = bytes(kopf.saveState().toHex()).decode("ascii")

    def menue(pos):
        m = QMenu(baum)
        modell = baum.model()
        sichtbar = [i for i in range(kopf.count()) if not kopf.isSectionHidden(i)]
        for i in range(kopf.count()):
            name = modell.headerData(i, Qt.Horizontal) or ""
            act = m.addAction(str(name))
            act.setCheckable(True)
            act.setChecked(not kopf.isSectionHidden(i))
            act.setEnabled(i != 0 and not (len(sichtbar) == 1 and i in sichtbar))    # erste Spalte bleibt
            act.toggled.connect(lambda an, i=i: (kopf.setSectionHidden(i, not an), sichern()))
        m.addSeparator()
        m.addAction(_("Reset columns"), lambda: (kopf.restoreState(standard), app.e.pop(schluessel, None)))
        m.exec(kopf.mapToGlobal(pos))

    kopf.setContextMenuPolicy(Qt.CustomContextMenu)
    kopf.customContextMenuRequested.connect(menue)
    kopf.sectionResized.connect(sichern)
    kopf.sectionMoved.connect(sichern)
    kopf.sortIndicatorChanged.connect(sichern)

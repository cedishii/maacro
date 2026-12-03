"""Anime Crossover's Stats page: wins / losses (this session, today, all time), the drops,
per act, the last 14 days and the latest runs."""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton, QScrollArea, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from maacro.ui import theme

from . import history

LATEST = 40


def _tile(title: str) -> tuple[QFrame, QLabel, QLabel]:
    frame = QFrame(objectName="Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 10, 14, 10)
    layout.addWidget(QLabel(title, objectName="Muted"))
    value = QLabel("—", objectName="StatValue")
    note = QLabel("", objectName="Muted")
    layout.addWidget(value)
    layout.addWidget(note)
    return frame, value, note


def _table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setMinimumHeight(170)
    return table


def _item(text: str, color: str | None = None) -> QTableWidgetItem:
    from PySide6.QtGui import QColor
    item = QTableWidgetItem(text)
    if color:
        item.setForeground(QColor(color))
    return item


def _amount(totals, item: str) -> str:
    """"1,224", "1,224 (+2 unread)", or for a card with no count (a unit): "no count ×2"."""
    if item not in totals.times:
        return "—"
    unread = totals.unread.get(item, 0)
    if item not in totals.drops:
        return f"no count ×{unread}"
    return f"{totals.drops[item]:,}" + (f"  (+{unread} unread)" if unread else "")


class StatsPage(QWidget):
    def __init__(self, session=lambda: (0, 0), runs_dir: Path | None = None):
        super().__init__()
        self._session = session                 # () -> (won, lost) this session (the Main page counts)
        self._runs_dir = runs_dir
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(QLabel("Stats", objectName="PageTitle"))
        top.addStretch()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        folder = QPushButton("Open runs folder")
        folder.setToolTip("runs.csv and every match's end screen")
        folder.clicked.connect(self._open_folder)
        top.addWidget(refresh)
        top.addWidget(folder)
        root.addLayout(top)

        tiles = QGridLayout()
        tiles.setSpacing(10)
        self.tiles = {}
        for i, (key, title) in enumerate((("session", "This session"), ("today", "Today"),
                                          ("all", "All time"), ("rate", "Win rate (all time)"),
                                          ("time", "Average match"), ("runs_hour", "Matches per hour (today)"))):
            frame, value, note = _tile(title)
            tiles.addWidget(frame, i // 3, i % 3)
            self.tiles[key] = (value, note)
        root.addLayout(tiles)

        from games.anime_adventures.app.ui.charts import DayChart     # the same chart as AA's Stats
        root.addWidget(QLabel("Last 14 days", objectName="PanelTitle"))
        self.chart = DayChart()
        self.chart.setMinimumHeight(150)
        root.addWidget(self.chart)

        root.addWidget(QLabel("Drops", objectName="PanelTitle"))
        self.drops = _table(["Item", "Today", "All time", "Dropped in"])
        self.drops.setToolTip("Amounts add up the counts read off the end screens; a count that couldn't "
                              "be read is listed as unread (check its picture in the runs folder).")
        root.addWidget(self.drops)
        root.addWidget(QLabel("Per act", objectName="PanelTitle"))
        self.acts = _table(["Act", "Matches", "Won", "Lost", "Win rate", "Average"])
        self.acts.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.acts)
        root.addWidget(QLabel(f"Latest {LATEST} matches", objectName="PanelTitle"))
        self.latest = _table(["When", "Act", "Result", "Time", "Drops"])
        header = self.latest.horizontalHeader()
        for column in range(4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.latest.setMinimumHeight(260)
        root.addWidget(self.latest)
        self.refresh()

    def showEvent(self, event) -> None:
        self.refresh()
        super().showEvent(event)

    def refresh(self) -> None:
        runs = history.load(self._runs_dir)
        now = datetime.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        all_time, today = history.totals(runs), history.totals(runs, midnight)
        won, lost = self._session()
        self._set("session", f"{won} – {lost}", "won – lost")
        self._set("today", f"{today.wins} – {today.losses}", f"{today.runs} matches")
        self._set("all", f"{all_time.wins} – {all_time.losses}", f"{all_time.runs} matches")
        self._set("rate", f"{all_time.rate:.0%}" if all_time.runs else "—",
                  f"today {today.rate:.0%}" if today.runs else "",
                  theme.WIN if all_time.rate >= 0.8 else theme.WARN if all_time.rate >= 0.5 else theme.LOSS)
        self._set("time", history.hms(all_time.avg_seconds), "from the start to the end screen")
        first_today = min((r.time for r in runs if r.time >= midnight), default=None)
        hours = (now - first_today).total_seconds() / 3600 if first_today else 0
        self._set("runs_hour", f"{today.runs / hours:.1f}" if hours > 0.1 else "—", "since the first match today")
        self.chart.set_days(history.daily(runs))

        items = sorted(all_time.times, key=lambda k: (-all_time.drops.get(k, 0), -all_time.times[k], k))
        self._fill(self.drops, [[_item(k), _item(_amount(today, k)), _item(_amount(all_time, k)),
                                 _item(f"{all_time.times[k]} match{'es' if all_time.times[k] != 1 else ''}")]
                                for k in items])
        acts = history.per_act(runs)
        self._fill(self.acts, [[_item(a), _item(str(t.runs)), _item(str(t.wins), theme.WIN),
                                _item(str(t.losses), theme.LOSS if t.losses else None), _item(f"{t.rate:.0%}"),
                                _item(history.hms(t.avg_seconds))]
                               for a, t in sorted(acts.items(), key=lambda p: -p[1].runs)])
        rows = []
        newest = [run for _, run in sorted(enumerate(runs), key=lambda p: (p[1].time, p[0]), reverse=True)]
        for r in newest[:LATEST]:
            drops = ", ".join(f"{n} x{c}" if c is not None else n for n, c in r.drops) or "—"
            rows.append([_item(r.time.strftime("%m-%d %H:%M")), _item(r.act),
                         _item("Won" if r.won else "Lost", theme.WIN if r.won else theme.LOSS),
                         _item(history.hms(r.seconds)), _item(drops)])
        self._fill(self.latest, rows)

    def _set(self, key: str, value: str, note: str, color: str | None = None) -> None:
        label, note_label = self.tiles[key]
        label.setText(value)
        label.setStyleSheet(f"color: {color};" if color else "")
        note_label.setText(note)

    @staticmethod
    def _fill(table: QTableWidget, rows) -> None:
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, item in enumerate(row):
                table.setItem(r, c, item)

    def _open_folder(self) -> None:
        folder = self._runs_dir or history.RUNS_DIR
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(folder))                      # noqa: S606  (Explorer, the player's own folder)

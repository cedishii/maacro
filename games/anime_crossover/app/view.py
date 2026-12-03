"""Anime Crossover in the MAACRO window: the mode and its stage, the match
plan (saved by name), what to do at the end, Start / Stop and the log."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from maacro.ui import theme

from . import plan as plans
from .catalogue import (BY_KEY, CAVERNS, DIFFICULTIES, END_ACTIONS, JOIN, MODES, RAID_MAPS, RIFTS,
                        STORY_MAPS, STORY_STAGES)
from .settings import CrossoverSettings

LOG_DIR = Path(__file__).resolve().parents[1] / "logs"
LEVEL_COLOURS = {"Info": theme.TEXT, "Warn": theme.WARN, "Error": theme.LOSS, "Success": theme.WIN}


def panel(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame(objectName="Panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(10)
    layout.addWidget(QLabel(title, objectName="PanelTitle"))
    return frame, layout


LABEL_WIDTH = 80


def label(text: str) -> QLabel:
    widget = QLabel(text)
    widget.setMinimumWidth(LABEL_WIDTH)
    return widget


def choice_box(values, current: str) -> QComboBox:
    box = QComboBox()
    box.addItems(list(values))
    if current in values:
        box.setCurrentText(current)
    return box


class AnimeCrossoverView(QWidget):
    def __init__(self, parent: QWidget | None = None, settings_path: Path | None = None,
                 log_dir: Path | None = None, plans_dir: Path | None = None, runs_dir: Path | None = None):
        super().__init__(parent)
        self._settings_path = settings_path
        self._log_dir = log_dir or LOG_DIR
        self._plans_dir = plans_dir
        self._runs_dir = runs_dir
        self.settings = CrossoverSettings.load(settings_path)
        self.picker = None
        self.recorder = None
        self.wins = self.losses = 0

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._sidebar())

        page = QWidget()
        self.main_page = page
        columns = QHBoxLayout(page)
        columns.setContentsMargins(24, 20, 24, 20)
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(QLabel("Anime Crossover", objectName="PageTitle"))
        left.addWidget(self._mode_panel())
        left.addWidget(self._run_panel())
        left.addStretch()
        columns.addLayout(left, 2)
        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(self._plan_panel(), 3)
        right.addWidget(self._log_panel(), 2)
        columns.addLayout(right, 3)
        from .placement_page import PlacementPage
        self.placement = PlacementPage(self.plan_name, plans_dir,
                                       capture=self._capture_roblox, log=self.log)
        self.placement.saved.connect(self._placement_saved)
        from .stats_page import StatsPage
        self.stats = StatsPage(lambda: (self.wins, self.losses), runs_dir)
        self.pages = QStackedWidget()
        self.pages.addWidget(page)
        self.pages.addWidget(self.stats)
        self.pages.addWidget(self.placement)
        root.addWidget(self.pages, 1)
        self._show_mode()

        # F1 / F3 (the keys set on the Settings page) start / stop - only while this game is
        # the one open (live: F1 pressed for Crossover started the Anime Adventures macro).
        self.active = True
        self._keys_down: set[int] = set()
        self._hotkeys = QTimer(self, interval=80, timeout=self._poll_hotkeys)
        self._hotkeys.start()

    def set_active(self, on: bool) -> None:
        self.active = on

    def hotkeys(self) -> tuple[int, int]:
        from .shared import AppSettings, hotkey_vk
        try:
            s = AppSettings.load()
            return hotkey_vk(s.start_key) or 0x70, hotkey_vk(s.stop_key) or 0x72
        except Exception:
            return 0x70, 0x72                                       # F1, F3

    def _poll_hotkeys(self) -> None:
        if not self.active:
            self._keys_down.clear()
            return
        from .shared import inp
        start_vk, stop_vk = getattr(self, "_vks", None) or self.hotkeys()
        self._vks = (start_vk, stop_vk)
        for vk, action in ((start_vk, self.start), (stop_vk, self.stop)):
            if inp.is_pressed(vk):
                if vk not in self._keys_down:
                    self._keys_down.add(vk)
                    action()
            else:
                self._keys_down.discard(vk)

    # --- layout -------------------------------------------------------------------
    def _sidebar(self) -> QWidget:
        sidebar = QWidget(objectName="Sidebar")
        sidebar.setFixedWidth(84)
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(8, 0, 8, 12)
        side.setSpacing(4)
        brand = QLabel("MAACRO", objectName="Brand")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(brand)
        group = QButtonGroup(self)
        self.nav = {}
        for index, (icon, text) in enumerate((("▦", "Main"), ("▤", "Stats"), ("◎", "Placement"))):
            button = QToolButton(objectName="NavButton")
            button.setText(f"{icon}\n{text}")
            button.setCheckable(True)
            button.setChecked(index == 0)
            button.setFixedSize(68, 54)
            button.clicked.connect(lambda _=False, i=index: self.show_page(i))
            group.addButton(button)
            side.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
            self.nav[text] = button
        side.addStretch()
        return sidebar

    def show_page(self, index: int) -> None:
        if index == 2:
            self.placement.reload()              # this act's screenshot and pins
        self.pages.setCurrentIndex(index)
        self.nav[("Main", "Stats", "Placement")[index]].setChecked(True)

    def _mode_panel(self) -> QFrame:
        frame, layout = panel("Mode")
        s = self.settings
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        self.mode_box = QComboBox()
        for mode in MODES:
            self.mode_box.addItem(mode.name if mode.ready else f"{mode.name} (soon)", mode.key)
        self.mode_box.setCurrentIndex(max(0, self.mode_box.findData(s.mode)))
        self.mode_box.currentIndexChanged.connect(self._changed)
        form.addRow(label("Mode"), self.mode_box)
        layout.addLayout(form)

        self.choices = QStackedWidget(objectName="Choices")
        self.choices.setStyleSheet("#Choices, #Choices > QWidget { background: transparent; }")
        self.story_map = choice_box(STORY_MAPS, s.story_map)
        self.story_stage = choice_box(STORY_STAGES, s.story_stage)
        self.difficulty = choice_box(DIFFICULTIES, s.difficulty)
        self.cavern = choice_box(CAVERNS, s.cavern)
        self.cavern_difficulty = choice_box(DIFFICULTIES, s.cavern_difficulty)
        self.raid_map = choice_box(RAID_MAPS, s.raid_map)
        self.rift = choice_box(RIFTS, s.rift)
        self._pages = {}
        for key, rows in (("story", [("Map", self.story_map), ("Stage", self.story_stage),
                                     ("Difficulty", self.difficulty)]),
                          ("caverns", [("Cavern", self.cavern), ("Difficulty", self.cavern_difficulty)]),
                          ("raid", [("Map", self.raid_map)]),
                          ("rifts", [("Rift", self.rift)])):
            holder = QWidget()
            rows_form = QFormLayout(holder)
            rows_form.setContentsMargins(0, 0, 0, 0)
            rows_form.setHorizontalSpacing(14)
            for text, box in rows:
                rows_form.addRow(label(text), box)
                box.currentIndexChanged.connect(self._changed)
            self._pages[key] = holder
            self.choices.addWidget(holder)
        layout.addWidget(self.choices)

        join_form = QFormLayout()
        join_form.setHorizontalSpacing(14)
        self.join = choice_box(JOIN, s.join)
        self.join.setToolTip("Select plays on your own; Matchmaking finds other players.")
        self.join.currentIndexChanged.connect(self._changed)
        join_form.addRow(label("Start with"), self.join)
        self.end_action = choice_box(END_ACTIONS, s.end_action)
        self.end_action.setToolTip("What to press on the end screen.")
        self.end_action.currentIndexChanged.connect(self._changed)
        join_form.addRow(label("At the end"), self.end_action)
        layout.addLayout(join_form)
        self.mode_note = QLabel("", objectName="Muted")
        self.mode_note.setWordWrap(True)
        layout.addWidget(self.mode_note)
        return frame

    def _run_panel(self) -> QFrame:
        frame, layout = panel("Run")
        row = QHBoxLayout()
        start_vk, stop_vk = self.hotkeys()
        self.start_button = QPushButton(f"Start (F{start_vk - 0x6F})", objectName="StartButton")
        self.stop_button = QPushButton(f"Stop (F{stop_vk - 0x6F})")
        self.start_button.clicked.connect(self.start)
        self.stop_button.clicked.connect(self.stop)
        row.addWidget(self.start_button)
        row.addWidget(self.stop_button)
        layout.addLayout(row)
        self.status_label = QLabel("Not running", objectName="Muted")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.score_label = QLabel("This session: 0 won · 0 lost")
        layout.addWidget(self.score_label)
        return frame

    def _plan_panel(self) -> QFrame:
        frame, layout = panel("Match plan")
        top = QHBoxLayout()
        self.plan_label = QLabel("", objectName="PanelTitle")
        self.plan_label.setToolTip("Each mode / map / act has its own plan, walk, pins and screenshot - "
                                   "pick it under Mode on the left.")
        top.addWidget(self.plan_label, 1)
        self.plan_buttons = []
        for text, slot, tip in (("Save", self.save_plan, "Save this act's plan."),
                                ("Copy from…", self.copy_plan_from,
                                 "Start this act from another act's plan (its walk, pins and screenshot)."),
                                ("Clear", self.delete_plan, "Delete this act's plan, pins and screenshot."),
                                ("Record walk", self.record_walk,
                                 "Walk from the spawn once in Roblox; the plan's walk line is replaced."),
                                ("Save view", self.save_view,
                                 "Stand where the walk ends (camera as you play) and press this: the "
                                 "plan's spots are kept on the same places when the view is a bit off.")):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            top.addWidget(button)
            self.plan_buttons.append(button)
        layout.addLayout(top)
        self.plan_text = QPlainTextEdit()
        self.plan_text.setPlaceholderText("One step per line: walk, place, ready, auto, wave, wait, key")
        self.plan_text.setToolTip(plans.__doc__)
        layout.addWidget(self.plan_text, 1)
        self.plan_note = QLabel("", objectName="Muted")
        self.plan_note.setWordWrap(True)
        layout.addWidget(self.plan_note)
        plans.ensure_default(self._plans_dir)
        self._loaded_plan = ""
        self._plan_picked(self.plan_name())
        return frame

    # --- plans: one per mode / map / act -------------------------------------------
    def plan_name(self) -> str:
        return plans.container(self.settings)

    def _follow_container(self, previous: str) -> None:
        """Mode / map / act changed: show that act's own plan (keeping unsaved edits only if asked)."""
        name = self.plan_name()
        if name == previous:
            return
        if self.plan_text.toPlainText() != self._loaded_plan:
            answer = QMessageBox.question(self, "Unsaved plan",
                                          f"Save the changes to {plans.container_label(previous)} first?")
            if answer == QMessageBox.StandardButton.Yes:
                try:
                    plans.save_plan(previous, self.plan_text.toPlainText(), self._plans_dir)
                except ValueError as error:
                    self.log(f"Not saved — {error}", "Warn")
        self._plan_picked(name)
        if self.pages.currentIndex() == 2:
            self.placement.reload()

    @staticmethod
    def _capture_roblox():
        from .shared import capture_window, find_roblox_window
        hwnd = find_roblox_window()
        return capture_window(hwnd) if hwnd else None

    def _placement_saved(self, name: str) -> None:
        """The Placement page wrote the plan: show it on Main."""
        if self.plan_name() == name:
            self._plan_picked(name)
        self.plan_note.setText("Updated from the Placement page.")

    def _plan_picked(self, name: str) -> None:
        text = plans.load_plan(name, self._plans_dir)
        self.plan_text.setPlainText(text)
        self._loaded_plan = self.plan_text.toPlainText()
        self.plan_label.setText(f"Plan for: {plans.container_label(name)}")
        exists = (plans.plan_dir(name, self._plans_dir) / plans.PLAN_FILE).exists()
        self.plan_note.setText("" if exists else "No plan for this act yet — pin units on the Placement "
                               "page, or Copy from another act.")

    def _plan_ok(self) -> bool:
        try:
            steps = plans.parse_plan(self.plan_text.toPlainText())
        except ValueError as error:
            self.plan_note.setText(f"Not saved — {error}")
            return False
        self.plan_note.setText(f"{len(steps)} steps.")
        return True

    def save_plan(self) -> None:
        name = self.plan_name()
        if self._plan_ok():
            plans.save_plan(name, self.plan_text.toPlainText(), self._plans_dir)
            self._loaded_plan = self.plan_text.toPlainText()
            self.plan_note.setText(f"Saved {plans.container_label(name)}.")

    def copy_plan_from(self) -> None:
        name = self.plan_name()
        others = [n for n in plans.plan_names(self._plans_dir) if n != name]
        if not others:
            self.plan_note.setText("No other act has a plan yet.")
            return
        labels = [plans.container_label(n) for n in others]
        label, ok = QInputDialog.getItem(self, "Copy from", f"Start {plans.container_label(name)} from:",
                                         labels, 0, False)
        if not ok:
            return
        source = others[labels.index(label)]
        if (plans.plan_dir(name, self._plans_dir) / plans.PLAN_FILE).exists():
            answer = QMessageBox.question(self, "Copy from", f"Replace {plans.container_label(name)}'s plan, "
                                          "pins and screenshot?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        plans.copy_plan(source, name, self._plans_dir)
        self._plan_picked(name)
        self.plan_note.setText(f"Copied from {label}. Retake the screenshot if this act looks different.")

    def delete_plan(self) -> None:
        name = self.plan_name()
        answer = QMessageBox.question(self, "Clear plan", f"Delete {plans.container_label(name)}'s plan, pins "
                                      "and screenshot?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        plans.delete_plan(name, self._plans_dir)
        self._plan_picked(name)

    def save_view(self) -> None:
        from .shared import capture_window, find_roblox_window
        hwnd = find_roblox_window()
        frame = capture_window(hwnd) if hwnd else None
        if frame is None:
            self.plan_note.setText("Roblox isn't open (or is minimised).")
            return
        import cv2
        path = plans.reference_path(self.plan_name(), self._plans_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(path), frame[:, :, :3])
        self.plan_note.setText("Saved this view for the plan.")

    def record_walk(self) -> None:
        if self.recorder is not None and self.recorder.isRunning():
            return
        from .shared import WalkRecorder
        self.recorder = WalkRecorder(parent=self)
        self.recorder.status.connect(lambda text: self.log(text.replace("into the door", "from the spawn")
                                                           .replace("once you're in", "once you're there")))
        self.recorder.failed.connect(lambda text: self.log(text, "Warn"))
        self.recorder.done.connect(self._walk_recorded)
        self.recorder.start()

    def _walk_recorded(self, route: str, sprint: bool) -> None:
        self.set_walk(f"walk {'sprint ' if sprint else ''}{route}")
        self.log(f"Walk recorded: {route}" + (" (sprinting)" if sprint else "") + ". Press Save to keep it.",
                 "Success")

    def set_walk(self, walk_line: str) -> None:
        """Replace the plan's walk line (or put one first)."""
        lines = self.plan_text.toPlainText().splitlines()
        for i, line in enumerate(lines):
            if line.strip().lower().startswith("walk "):
                lines[i] = walk_line
                break
        else:
            first = next((i for i, line in enumerate(lines) if line.strip() and not line.strip().startswith("#")),
                         len(lines))
            lines.insert(first, walk_line)
        self.plan_text.setPlainText("\n".join(lines) + "\n")

    def _log_panel(self) -> QFrame:
        frame, layout = panel("Process Log")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        layout.addWidget(self.log_view, 1)
        return frame

    # --- settings -----------------------------------------------------------------
    def _changed(self, *_args) -> None:
        previous = self.plan_name() if hasattr(self, "_loaded_plan") else None
        s = self.settings
        s.mode = self.mode_box.currentData()
        s.story_map, s.story_stage = self.story_map.currentText(), self.story_stage.currentText()
        s.difficulty = self.difficulty.currentText()
        s.cavern, s.cavern_difficulty = self.cavern.currentText(), self.cavern_difficulty.currentText()
        s.raid_map, s.rift, s.join = self.raid_map.currentText(), self.rift.currentText(), self.join.currentText()
        s.end_action = self.end_action.currentText()
        self._save_settings()
        self._show_mode()
        if previous is not None:
            self._follow_container(previous)

    def _save_settings(self) -> None:
        try:
            self.settings.save(self._settings_path)
        except OSError as error:
            self.log(f"Settings not saved: {error}", "Warn")

    def _show_mode(self) -> None:
        mode = BY_KEY[self.settings.mode]
        self.choices.setCurrentWidget(self._pages[mode.key])
        self.mode_note.setText(mode.note if mode.ready else f"Not ready yet. {mode.note}")
        self._set_running(self.busy())

    # --- running ------------------------------------------------------------------
    def busy(self) -> bool:
        return self.picker is not None and self.picker.isRunning()

    def start(self) -> None:
        if self.busy():
            return
        mode = BY_KEY[self.settings.mode]
        if not mode.ready:
            self.log(f"{mode.name} isn't built yet: {mode.note}", "Warn")
            return
        try:
            steps = plans.parse_plan(self.plan_text.toPlainText())
        except ValueError as error:
            self.log(f"The plan has a mistake — {error}", "Error")
            return
        if not steps:
            self.log("The plan is empty.", "Error")
            return
        from .runner import MatchRunner
        self.picker = MatchRunner(CrossoverSettings(**vars(self.settings)), self.plan_text.toPlainText(), self,
                                  reference=plans.reference_path(self.plan_name(), self._plans_dir))
        self.picker.runs_dir = self._runs_dir
        self.picker.finished_run.connect(self._count)
        self.picker.log.connect(self.log)
        self.picker.status.connect(lambda text: self.status_label.setText(text or "Not running"))
        self.picker.finished.connect(lambda: self._set_running(False))
        self.log(f"Start: {mode.name} — {self._summary()}.", "Info")
        self._set_running(True)
        self.picker.start()

    def stop(self) -> None:
        if self.busy():
            self.log("Stopping…", "Info")
            self.picker.requestInterruption()

    def _summary(self) -> str:
        s = self.settings
        if s.mode == "story":
            return f"{s.story_map}, {s.story_stage}, {s.difficulty}, {s.join}, its own plan, then {s.end_action}"
        if s.mode == "caverns":
            return f"{s.cavern}, {s.cavern_difficulty}, {s.join}, its own plan, then {s.end_action}"
        return ""

    def _count(self, won: bool) -> None:
        if won:
            self.wins += 1
        else:
            self.losses += 1
        self.score_label.setText(f"This session: {self.wins} won · {self.losses} lost")
        if self.pages.currentIndex() == 1:
            self.stats.refresh()

    def _set_running(self, running: bool) -> None:
        self.start_button.setEnabled(not running and BY_KEY[self.settings.mode].ready)
        self.stop_button.setEnabled(running)
        for box in (self.mode_box, self.join, self.end_action, *self.plan_buttons,
                    *self._all_choice_boxes()):
            box.setEnabled(not running)
        self.plan_text.setReadOnly(running)
        if not running:
            self.status_label.setText("Not running")

    def _all_choice_boxes(self):
        return (self.story_map, self.story_stage, self.difficulty, self.cavern, self.cavern_difficulty,
                self.raid_map, self.rift)

    def log(self, text: str, level: str = "Info") -> None:
        now = datetime.now()
        colour = LEVEL_COLOURS.get(level, theme.TEXT)
        self.log_view.appendHtml(f'<span style="color:{theme.MUTED}">{now:%H:%M:%S}</span> '
                                 f'<span style="color:{colour}">{_escape(text)}</span>')
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            with open(self._log_dir / f"{now:%Y-%m-%d}.log", "a", encoding="utf-8") as file:
                file.write(f"{now:%H:%M:%S} [{level}] {text}\n")
        except OSError:
            pass

    def shutdown(self) -> None:
        for thread in (self.picker, self.recorder):
            if thread is not None and thread.isRunning():
                thread.requestInterruption()
                thread.wait(3000)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

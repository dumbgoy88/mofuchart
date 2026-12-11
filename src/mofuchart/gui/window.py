"""MofuChart's desktop studio and job coordination."""

import json
from dataclasses import asdict, replace
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSlider, QTableWidget, QTableWidgetItem, QTabWidget,
    QTextBrowser, QVBoxLayout, QWidget,
)

from . import backend
from .preview import Preview
from .tapping import TapPage
from .style import Cover, Mascot, apply_theme, puppy_icon
from .timeline import Timeline, timestamp
from .worker import Job


FILE_ROLE = Qt.ItemDataRole.UserRole
WEIGHTS = {
    "vocal_emphasis": "Vocal emphasis", "instrumental_emphasis": "Instrumental emphasis",
    "density": "Density", "holds": "Holds", "slides": "Slides",
    "multi_notes": "Simultaneous inputs", "complexity": "Complexity",
}
CANCELLABLE = {"analysis", "generate", "open", "batch", "regenerate"}
LOCKS_PREVIEW = {"open", "generate", "install", "uninstall", "regenerate", "convert"}
CHART_COLUMNS = ("Difficulty", "Stars", "Onsets", "Avg NPS", "Holds", "Chords", "Slides (chains)",
                 "Officialness", "After edits")
CANDIDATE_COLUMNS = ("Extreme", "Style", "Pick score", "Officialness", "Stars", "Avg NPS", "Raw align",
                     "Vocal align", "Vocal cover", "Overlaps t/p/c")


def button(label, callback, primary=False):
    control = QPushButton(label)
    control.clicked.connect(callback)
    if primary:
        control.setObjectName("primary")
    return control


def label(text, role="muted"):
    control = QLabel(text)
    control.setObjectName(role)
    control.setTextFormat(Qt.TextFormat.PlainText)
    return control


def card(title):
    control = QFrame()
    control.setObjectName("card")
    layout = QVBoxLayout(control)
    layout.setContentsMargins(15, 12, 15, 13)
    layout.addWidget(label(title, "heading"))
    return control, layout


def scrollable(widget):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(widget)
    return scroll


def table(columns, name):
    control = QTableWidget(0, len(columns))
    control.setHorizontalHeaderLabels(columns)
    control.setAccessibleName(name)
    control.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    control.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    control.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    control.setShowGrid(False)
    control.setWordWrap(False)
    control.setAlternatingRowColors(True)
    control.verticalHeader().hide()
    control.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    control.horizontalHeader().setSectionResizeMode(columns.index("Style") if "Style" in columns else 0,
                                                    QHeaderView.ResizeMode.ResizeToContents)
    control.horizontalHeader().setMinimumSectionSize(52)
    return control


def fill(control, rows):
    control.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            control.setItem(row, column, item)
    # Show every row; the page scrolls instead of the table.
    control.resizeRowsToContents()
    height = control.horizontalHeader().sizeHint().height() + sum(map(control.rowHeight, range(len(rows))))
    control.setFixedHeight(height + 2 * control.frameWidth() + 4)


def number(value, pattern="{:g}"):
    return "—" if value is None else pattern.format(value)


def list_item(title, data, details=""):
    item = QListWidgetItem(title)
    item.setData(FILE_ROLE, data)
    if details:
        item.setToolTip(details)
    return item


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings("MofuChart", "Studio")
        self.audio_path = self.video_path = None
        self.document = self.media = None
        self.job = None
        self.operation = self.success = None
        self.closing = False
        self.output_source = None
        self.queue = []
        self.setWindowTitle("MofuChart Studio")
        self.setWindowIcon(puppy_icon())
        self.resize(1160, 900)
        self.setMinimumSize(780, 640)
        self.setAcceptDrops(True)

        self.mascot = Mascot()
        self.theme = QPushButton("Dark mode")
        self.theme.setCheckable(True)
        self.theme.setChecked(self.settings.value("dark", False, type=bool))
        self.theme.toggled.connect(self.toggle_theme)
        header = QHBoxLayout()
        header.addWidget(self.mascot)
        brand = QVBoxLayout()
        brand.addStretch()
        brand.addWidget(label("MofuChart", "brand"))
        brand.addWidget(label("Rhythm chart studio"))
        brand.addStretch()
        header.addLayout(brand)
        header.addStretch()
        header.addWidget(self.theme)

        self.status = label("Drop a song or browse for audio to get started.")
        self.status.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(126)
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.cancel = button("Cancel job", self.cancel_job)
        self.cancel.hide()
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(self.progress)
        footer.addWidget(self.cancel)

        self.tabs = QTabWidget()
        self.studio = self.build_studio()
        self.preview = Preview()
        self.preview.message.connect(self.set_status)
        self.preview.saved.connect(self.edits_saved)
        self.preview.regenerate.connect(self.regenerate_section)
        self.preview.revert.connect(self.revert_edits)
        self.export_page = self.build_export()
        self.queue_page = self.build_queue()
        self.cache_page = self.build_cache()
        self.tabs.addTab(self.studio, "Song studio")
        self.tabs.addTab(scrollable(self.preview), "Preview")
        self.tap_page = TapPage(self.settings)
        self.tap_page.generate_requested.connect(self.generate_with_taps)
        self.tabs.addTab(self.tap_page, "Tap")
        self.tabs.addTab(self.export_page, "Export && report")
        self.tabs.addTab(self.queue_page, "Queue && history")
        self.tabs.addTab(self.cache_page, "Analysis cache")

        root = QWidget()
        root.setObjectName("page")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 12, 20, 13)
        layout.setSpacing(9)
        layout.addLayout(header)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(footer)
        self.setCentralWidget(root)
        shortcut = QShortcut(QKeySequence.StandardKey.Open, self)
        shortcut.activated.connect(self.browse_audio)
        self.history = self.read_history()
        self.refresh_history()
        self.refresh_cache()
        self.refresh_installed()
        self.toggle_theme(self.theme.isChecked())

    def build_studio(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(1, 4, 1, 6)
        columns = QHBoxLayout()
        media, media_layout = card("Song & media")
        files = QFrame()
        files.setObjectName("drop")
        file_layout = QHBoxLayout(files)
        file_layout.setContentsMargins(10, 10, 10, 10)
        self.cover = Cover()
        file_layout.addWidget(self.cover)
        pickers = QVBoxLayout()
        self.audio_label = label("Drop audio here")
        self.audio_label.setWordWrap(True)
        self.video_label = label("No video selected")
        self.video_label.setWordWrap(True)
        self.audio_button = button("Browse audio…", self.browse_audio)
        self.video_button = button("Add video…", self.browse_video)
        self.remove_video = button("Clear video", lambda: self.set_video(None))
        self.remove_video.setEnabled(False)
        pickers.addStretch()
        pickers.addWidget(self.audio_label)
        pickers.addWidget(self.audio_button)
        pickers.addWidget(self.video_label)
        video_actions = QHBoxLayout()
        video_actions.addWidget(self.video_button, 1)
        video_actions.addWidget(self.remove_video)
        pickers.addLayout(video_actions)
        pickers.addStretch()
        file_layout.addLayout(pickers, 1)
        media_layout.addWidget(files)

        self.fields = {}
        form = QFormLayout()
        for key, name, placeholder in (
            ("title", "Title", "Song title"), ("artist", "Artist", "Unknown artist"),
            ("composers", "Composer", "Separate names with ;"), ("creator", "Creator", "MofuChart"),
            ("vocals", "Vocalist", "Separate names with ;"),
        ):
            edit = QLineEdit(placeholderText=placeholder)
            edit.setAccessibleName(name)
            self.fields[key] = edit
            form.addRow(name, edit)
        self.fields["creator"].setText("MofuChart")
        media_layout.addLayout(form)
        media_layout.addStretch()

        chart, chart_layout = card("Chart settings")
        profiles = QHBoxLayout()
        self.profile = QComboBox()
        for name in backend.STYLES:
            self.profile.addItem("auto · compare and pick" if name == "auto" else name, name)
        self.profile.setAccessibleName("Charting style")
        self.profile.currentIndexChanged.connect(self.apply_profile)
        self.seed = QLineEdit("0")
        self.seed.setAccessibleName("Random seed")
        self.seed.setMaximumWidth(130)
        profiles.addWidget(QLabel("Style"))
        profiles.addWidget(self.profile, 1)
        profiles.addWidget(QLabel("Seed"))
        profiles.addWidget(self.seed)
        chart_layout.addLayout(profiles)
        source_form = QFormLayout()
        self.note_source = QComboBox()
        for source in backend.NOTE_SOURCES:
            self.note_source.addItem("Vocals · requires Demucs" if source == "vocals" else "Auto", source)
        self.note_source.setAccessibleName("Note source")
        source_form.addRow("Note source", self.note_source)
        self.lyrics = QLineEdit(placeholderText="Optional UTF-8 text file")
        self.vocal_model = QLineEdit(placeholderText="Automatic")
        self.vocal_language = QLineEdit(placeholderText="Detect automatically")
        source_form.addRow("Lyrics file", self.lyrics)
        source_form.addRow("Whisper model", self.vocal_model)
        source_form.addRow("Vocal language", self.vocal_language)
        self.note_source.currentIndexChanged.connect(self.update_vocal_fields)
        self.update_vocal_fields()
        chart_layout.addLayout(source_form)
        difficulties = QHBoxLayout()
        self.difficulties = {}
        for name in backend.DIFFICULTY_NAMES:
            check = QCheckBox(name.title())
            check.setChecked(True)
            self.difficulties[name] = check
            difficulties.addWidget(check)
        difficulties.addStretch()
        chart_layout.addLayout(difficulties)
        grid = QGridLayout()
        self.sliders = {}
        for row, (knob, name) in enumerate(WEIGHTS.items()):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setAccessibleName(name)
            slider.setRange(0, 300)
            reading = label("1.00")
            reading.setMinimumWidth(34)
            slider.valueChanged.connect(lambda value, display=reading: display.setText(f"{value / 100:.2f}"))
            grid.addWidget(QLabel(name), row, 0)
            grid.addWidget(slider, row, 1)
            grid.addWidget(reading, row, 2)
            self.sliders[knob] = slider
        chart_layout.addLayout(grid)
        self.style_hint = label("")
        self.style_hint.setWordWrap(True)
        chart_layout.addWidget(self.style_hint)
        chart_layout.addStretch()
        self.apply_profile()
        columns.addWidget(media, 5)
        columns.addWidget(chart, 6)
        layout.addLayout(columns)

        timing, timing_layout = card("Waveform & timing")
        self.detected = label("Waiting for audio analysis")
        self.detected.setWordWrap(True)
        timing_layout.addWidget(self.detected)
        timing_row = QHBoxLayout()
        self.override_bpm = QCheckBox("BPM override")
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(20, 400)
        self.bpm.setDecimals(3)
        self.bpm.setValue(120)
        self.bpm.setEnabled(False)
        self.bpm.setAccessibleName("Manual BPM")
        self.override_bpm.toggled.connect(self.bpm.setEnabled)
        self.override_offset = QCheckBox("Offset")
        self.offset = QDoubleSpinBox()
        self.offset.setRange(-60000, 3600000)
        self.offset.setDecimals(1)
        self.offset.setSuffix(" ms")
        self.offset.setEnabled(False)
        self.offset.setAccessibleName("First downbeat offset")
        self.override_offset.toggled.connect(self.offset.setEnabled)
        self.apply_timing = button("Update beat grid", self.analyze_source)
        for control in (self.override_bpm, self.bpm, self.override_offset, self.offset, self.apply_timing):
            timing_row.addWidget(control)
        timing_row.addStretch()
        self.wave_time = label("0:00.000")
        timing_row.addWidget(self.wave_time)
        timing_layout.addLayout(timing_row)
        self.waveform = Timeline()
        self.waveform.seek.connect(self.show_wave_position)
        timing_layout.addWidget(self.waveform)
        legend = label("Bar lines mark downbeats · Pink ticks mark vocal onsets")
        timing_layout.addWidget(legend)
        layout.addWidget(timing)

        actions = QHBoxLayout()
        self.output = QLineEdit(self.settings.value("output", str(Path.cwd() / "output"), type=str))
        self.output.setAccessibleName("Output directory")
        actions.addWidget(QLabel("Output"))
        actions.addWidget(self.output, 1)
        actions.addWidget(button("Browse…", self.browse_output))
        self.format = QComboBox()
        for key, name in backend.FORMATS.items():
            self.format.addItem(name, key)
        self.format.setAccessibleName("Generation export format")
        self.format.setToolTip("Experimental packages are written inside the Project Heartbeat folder")
        actions.addWidget(QLabel("Format"))
        actions.addWidget(self.format)
        self.generate_button = button("Generate", self.generate, primary=True)
        self.generate_button.setEnabled(False)
        self.apply_timing.setEnabled(False)
        actions.addWidget(self.generate_button)
        layout.addStretch()
        studio = QWidget()
        studio_layout = QVBoxLayout(studio)
        studio_layout.setContentsMargins(0, 0, 0, 0)
        studio_layout.addWidget(scrollable(page), 1)
        studio_layout.addLayout(actions)
        return studio

    def build_export(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(1, 4, 1, 0)
        export, export_layout = card("Export")
        row = QHBoxLayout()
        self.export_path = label("No export open")
        self.export_path.setWordWrap(True)
        row.addWidget(self.export_path, 1)
        row.addWidget(button("Open export…", self.browse_export))
        self.reveal = button("Show in files", self.reveal_export)
        self.reveal.setEnabled(False)
        row.addWidget(self.reveal)
        self.validate_button = button("Validate", self.validate_export)
        self.validate_button.setEnabled(False)
        row.addWidget(self.validate_button)
        export_layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Format"))
        self.convert_format = QComboBox()
        for key, name in backend.FORMATS.items():
            self.convert_format.addItem(name, key)
        self.convert_format.setAccessibleName("Conversion format")
        self.convert_format.currentIndexChanged.connect(self.update_convert)
        row.addWidget(self.convert_format)
        self.convert_button = button("Convert", self.convert_export)
        row.addWidget(self.convert_button)
        row.addStretch()
        self.install_button = button("Install to Project Heartbeat", self.install_export, primary=True)
        self.install_button.setEnabled(False)
        row.addWidget(self.install_button)
        export_layout.addLayout(row)
        self.format_hint = label("")
        self.format_hint.setWordWrap(True)
        export_layout.addWidget(self.format_hint)
        self.validation = QPlainTextEdit()
        self.validation.setReadOnly(True)
        self.validation.setPlaceholderText("Validation results appear here.")
        self.validation.setFixedHeight(66)
        export_layout.addWidget(self.validation)
        layout.addWidget(export)

        report, report_layout = card("Generation quality report")
        self.report_tabs = QTabWidget()
        scores = QWidget()
        scores_layout = QVBoxLayout(scores)
        scores_layout.setContentsMargins(0, 8, 0, 0)
        self.report_summary = label("Open or generate an export to see its scores.")
        self.report_summary.setWordWrap(True)
        scores_layout.addWidget(self.report_summary)
        self.score_table = table(CHART_COLUMNS, "Difficulty scores")
        scores_layout.addWidget(self.score_table)
        scores_layout.addWidget(label("Extreme candidates", "heading"))
        self.candidate_hint = label("")
        self.candidate_hint.setWordWrap(True)
        scores_layout.addWidget(self.candidate_hint)
        self.candidate_table = table(CANDIDATE_COLUMNS, "Extreme candidate comparison")
        self.candidate_table.itemSelectionChanged.connect(self.update_candidate_button)
        scores_layout.addWidget(self.candidate_table)
        row = QHBoxLayout()
        row.addStretch()
        self.candidate_button = button("Use selected as Extreme", self.use_candidate)
        self.candidate_button.setEnabled(False)
        row.addWidget(self.candidate_button)
        scores_layout.addLayout(row)
        scores_layout.addStretch()
        self.report = QTextBrowser()
        self.report.setOpenLinks(False)
        self.report_json = QPlainTextEdit()
        self.report_json.setReadOnly(True)
        self.report_tabs.addTab(scores, "Scores")
        self.report_tabs.addTab(self.report, "Summary")
        self.report_tabs.addTab(self.report_json, "JSON")
        self.report_tabs.setMinimumHeight(520)
        report_layout.addWidget(self.report_tabs, 1)
        layout.addWidget(report, 1)

        library, library_layout = card("Installed songs")
        self.data_root = QLineEdit(self.settings.value("heartbeat", str(backend.data_directory()), type=str))
        self.data_root.setAccessibleName("Project Heartbeat data directory")
        self.data_root.editingFinished.connect(self.refresh_installed)
        directory = QHBoxLayout()
        directory.addWidget(QLabel("Project Heartbeat data directory"))
        directory.addWidget(self.data_root, 1)
        directory.addWidget(button("Browse…", self.browse_library))
        library_layout.addLayout(directory)
        self.installed = QListWidget()
        self.installed.setAccessibleName("Installed MofuChart songs")
        self.installed.setFixedHeight(110)
        library_layout.addWidget(self.installed)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button("Detect Steam install", self.detect_steam))
        row.addWidget(button("Uninstall selected", self.remove_installed))
        library_layout.addLayout(row)
        layout.addWidget(library)
        self.update_convert()
        return scrollable(page)

    def build_queue(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(1, 4, 1, 0)
        batch, batch_layout = card("Batch queue")
        self.queue_list = QListWidget()
        self.queue_list.setAccessibleName("Queued audio files")
        batch_layout.addWidget(self.queue_list, 1)
        hint = label("Batch uses the current chart settings and each filename as its title.")
        hint.setWordWrap(True)
        batch_layout.addWidget(hint)
        row = QHBoxLayout()
        row.addWidget(button("Choose audio folder…", self.browse_batch))
        self.batch_button = button("Generate queue", self.generate_batch, primary=True)
        self.batch_button.setEnabled(False)
        row.addWidget(self.batch_button)
        batch_layout.addLayout(row)
        history, history_layout = card("Generation history")
        self.history_list = QListWidget()
        self.history_list.setAccessibleName("Generated exports")
        self.history_list.itemDoubleClicked.connect(lambda _item: self.reopen_history())
        self.history_list.currentItemChanged.connect(self.show_history_settings)
        history_layout.addWidget(self.history_list, 2)
        self.history_settings = QPlainTextEdit()
        self.history_settings.setReadOnly(True)
        self.history_settings.setPlaceholderText("Select an export to see its settings.")
        history_layout.addWidget(self.history_settings, 1)
        history_layout.addWidget(button("Reopen selected export", self.reopen_history))
        layout.addWidget(batch, 1)
        layout.addWidget(history, 1)
        return scrollable(page)

    def build_cache(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(1, 4, 1, 0)
        panel, content = card("Cached audio analyses")
        self.cache_summary = label("")
        content.addWidget(self.cache_summary)
        self.cache_list = QListWidget()
        self.cache_list.setAccessibleName("Cached analysis entries")
        content.addWidget(self.cache_list, 1)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Refresh", self.refresh_cache))
        self.cache_clear = button("Clear cache…", self.clear_cache)
        actions.addWidget(self.cache_clear)
        content.addLayout(actions)
        layout.addWidget(panel, 1)
        return page

    def toggle_theme(self, dark):
        self.settings.setValue("dark", dark)
        self.settings.sync()
        self.theme.setText("Light mode" if dark else "Dark mode")
        apply_theme(dark)
        self.mascot.dark = dark
        self.mascot.update()

    def set_status(self, message):
        self.status.setText(message.splitlines()[0] if message else "")
        self.status.setToolTip(message)

    def apply_profile(self, _index=None):
        name = self.profile.currentData()
        for knob, value in backend.STYLE_WEIGHTS[name].items():
            self.sliders[knob].setValue(round(value * 100))
        self.style_hint.setText(
            "Auto compares eight styles for Extreme on songs of 24 s or more. Only sliders you move override them."
            if name == "auto" else
            "Console charts use doubles and timed sustains." if name == "console" else ""
        )

    def show_wave_position(self, position):
        self.waveform.set_position(position)
        self.wave_time.setText(timestamp(position))
        if self.document and self.output_source == self.audio_path:
            self.preview.seek(position)

    def timing_options(self):
        return (self.bpm.value() if self.override_bpm.isChecked() else None,
                self.offset.value() if self.override_offset.isChecked() else None)

    def update_vocal_fields(self):
        for field in (self.lyrics, self.vocal_model, self.vocal_language):
            field.setEnabled(self.note_source.currentData() == "vocals")

    def options(self):
        bpm, offset = self.timing_options()

        def split(key):
            return tuple(part.strip() for part in self.fields[key].text().split(";") if part.strip())

        try:
            seed = int(self.seed.text())
        except ValueError as exc:
            raise ValueError("Enter a whole number for the seed.") from exc
        return backend.Options(
            self.fields["title"].text().strip(), self.fields["artist"].text().strip() or "Unknown artist",
            split("composers"), self.fields["creator"].text().strip() or "MofuChart", split("vocals"),
            tuple(name for name, check in self.difficulties.items() if check.isChecked()),
            self.profile.currentData(), {key: slider.value() / 100 for key, slider in self.sliders.items()},
            seed, bpm, offset, self.format.currentData(), self.note_source.currentData(),
            self.lyrics.text().strip(), self.vocal_model.text().strip(), self.vocal_language.text().strip(),
            str(taps) if (taps := self.tap_page.guide_path()) else "",
        )

    def restore_options(self, options):
        for field in ("title", "artist", "creator", "composers", "vocals"):
            value = options[field]
            self.fields[field].setText(value if isinstance(value, str) else "; ".join(value))
        for name, control in self.difficulties.items():
            control.setChecked(name in options["difficulties"])
        self.profile.setCurrentIndex(max(0, self.profile.findData(options["style"])))
        self.apply_profile()
        self.format.setCurrentIndex(max(0, self.format.findData(options.get("format", "heartbeat"))))
        self.note_source.setCurrentIndex(max(0, self.note_source.findData(options.get("note_source", "auto"))))
        for key in ("lyrics", "vocal_model", "vocal_language"):
            getattr(self, key).setText(options.get(key) or "")
        for key, value in options["weights"].items():
            if key in self.sliders:
                self.sliders[key].setValue(round(value * 100))
        self.seed.setText(str(options["seed"]))
        self.override_bpm.setChecked(options.get("bpm") is not None)
        self.override_offset.setChecked(options.get("offset_ms") is not None)
        if options.get("bpm") is not None:
            self.bpm.setValue(options["bpm"])
        if options.get("offset_ms") is not None:
            self.offset.setValue(options["offset_ms"])

    def browse_audio(self):
        if self.job:
            return
        extensions = " ".join("*" + item for item in sorted(backend.AUDIO_EXTENSIONS))
        path, _ = QFileDialog.getOpenFileName(self, "Choose audio", "", f"Audio ({extensions});;All files (*)")
        if path:
            self.load_audio(Path(path))

    def browse_video(self):
        extensions = " ".join("*" + item for item in sorted(backend.VIDEO_EXTENSIONS))
        path, _ = QFileDialog.getOpenFileName(self, "Choose video", "", f"Video ({extensions});;All files (*)")
        if path:
            self.set_video(Path(path))

    def set_video(self, path, apply_to_preview=True):
        self.video_path = path
        self.video_label.setText(path.name if path else "No video selected")
        self.video_label.setToolTip(str(path) if path else "")
        self.remove_video.setEnabled(path is not None)
        if apply_to_preview and self.document and self.output_source == self.audio_path:
            self.preview.set_video(path or self.document.video)

    def dragEnterEvent(self, event):
        if not self.job and event.mimeData().hasUrls() and any(
            url.isLocalFile() and Path(url.toLocalFile()).suffix.lower()
            in backend.AUDIO_EXTENSIONS | backend.VIDEO_EXTENSIONS for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.job:
            return
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        audio = next((path for path in paths if path.suffix.lower() in
                      backend.AUDIO_EXTENSIONS - backend.VIDEO_EXTENSIONS), None)
        video = next((path for path in paths if path.suffix.lower() in backend.VIDEO_EXTENSIONS), None)
        if audio:
            self.load_audio(audio)
        elif video and self.audio_path is None and video.suffix.lower() in backend.AUDIO_EXTENSIONS:
            self.load_audio(video)
        if video:
            self.set_video(video)
        event.acceptProposedAction()

    def select_audio(self, path):
        self.audio_path = path
        self.media = None
        self.tap_page.set_song(path)
        self.audio_label.setText(path.name)
        self.audio_label.setToolTip(str(path))
        self.cover.set_image(None)
        self.waveform.set_data(None)
        self.show_wave_position(0)

    def load_audio(self, path):
        if self.job:
            return
        self.select_audio(path)
        self.fields["title"].setText(path.stem)
        for name in ("artist", "composers", "vocals"):
            self.fields[name].clear()
        self.override_bpm.setChecked(False)
        self.override_offset.setChecked(False)
        self.set_video(None, apply_to_preview=False)
        self.detected.setText("Analyzing audio…")
        self.analyze_source()

    def analyze_source(self):
        if not self.audio_path or self.job:
            return
        path, previous = self.audio_path, self.media
        bpm, offset = self.timing_options()
        self.start_job(
            "analysis", lambda progress, check: backend.inspect_audio(path, bpm, offset, progress, check, previous),
            self.audio_ready,
        )

    def set_media(self, media, reset=True):
        self.media = media
        self.cover.set_image(QImage.fromData(media.artwork) if media.artwork else None)
        self.detected.setText(
            f"Detected {media.bpm:g} BPM · {media.meter}/4 · {media.backend} · "
            f"First downbeat {media.offset:g} ms"
        )
        if not self.override_bpm.isChecked():
            self.bpm.setValue(media.bpm)
        if not self.override_offset.isChecked():
            self.offset.setValue(media.offset)
        self.waveform.set_data(media.timeline, reset=reset)

    def audio_ready(self, media):
        self.set_media(media, reset=self.media is None)
        self.tap_page.set_media(media)
        self.mascot.set_state("idle")
        self.wave_time.setText(timestamp(self.waveform.track.position))
        self.set_status(f"Audio ready · {timestamp(media.timeline.duration)}")

    def browse_output(self):
        path = QFileDialog.getExistingDirectory(self, "Choose output folder", self.output.text())
        if path:
            self.output.setText(path)

    def output_directory(self):
        if not self.output.text().strip():
            raise ValueError("Choose an output folder.")
        path = Path(self.output.text()).expanduser().absolute()
        self.settings.setValue("output", str(path))
        return path

    def confirm_discard(self):
        if not self.document or not self.document.dirty:
            return True
        return QMessageBox.question(
            self, "Discard unsaved chart edits?", "The open export has unsaved edits.",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Discard

    def generate_with_taps(self):
        if not self.tap_page.guide_path():
            self.set_status("Tap some notes first, and keep 'Use taps when generating' checked.")
            return
        self.generate()

    def generate(self):
        if self.job or not self.audio_path or not self.confirm_discard():
            return
        try:
            options, output = self.options(), self.output_directory()
        except ValueError as exc:
            self.set_status(str(exc))
            return
        source, video = self.audio_path, self.video_path
        peaks = self.media.timeline.peaks if self.media else None

        def done(result):
            self.record(result.folder, source, video, options)
            try:
                self.open_document(backend.Export(result.folder), result.timeline, video, source)
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                self.set_status(f"Export saved · Preview failed to open · {exc}")
            else:
                self.tabs.setCurrentIndex(1)
                message = f"Export ready · {result.folder.name} · style {result.style}"
                if result.converted:
                    message += f" · EXPERIMENTAL package in {result.converted.relative_to(result.folder)}"
                self.set_status(message)
                if result.warnings:
                    self.validation.appendPlainText("\n".join(f"Conversion · {item}" for item in result.warnings))
            self.mascot.set_state("happy")

        def work(progress, check):
            return backend.generate(source, output, options, progress, check, peaks)

        self.start_job("generate", work, done)

    def browse_export(self):
        if self.job:
            return
        folder = QFileDialog.getExistingDirectory(self, "Open a Project Heartbeat export", self.output.text())
        if folder:
            self.load_export(Path(folder))

    def load_export(self, path, history=None):
        if self.job or not self.confirm_discard():
            return

        def work(progress, check):
            progress(0, "Opening export and reading its waveform…", "thinking")
            document = backend.Export(path)
            record = history or document.sidecar
            source = Path(record["source"]) if record.get("source") else document.audio
            if not source.is_file():
                source = document.audio
            video = Path(history["video"]) if history and history.get("video") else document.video
            if video and not video.is_file():
                video = document.video
            media = None
            if record.get("options") and source != document.audio:
                options = record["options"]
                try:
                    media = backend.inspect_audio(source, options.get("bpm"), options.get("offset_ms"), progress, check)
                except (OSError, ValueError, RuntimeError):
                    pass
            peaks = media.timeline.peaks if media else backend.waveform(document.audio)
            data = document.grid(peaks)
            if media:
                data = replace(media.timeline, sections=document.sections or media.timeline.sections)
            return document, data, media, source, video

        def done(result):
            document, data, media, source, video = result
            self.select_audio(source)
            if history:
                self.output.setText(str(path.parent))
                self.restore_options(history["options"])
            else:
                song = document.song
                defaults = asdict(backend.Options(
                    song["title"], song.get("artist", ""), tuple(song.get("composers", [])),
                    song.get("creator", "MofuChart"), tuple(song.get("vocals", [])),
                    tuple(document.charts),
                ))
                defaults["note_source"] = document.report.get("note_source", "auto")
                self.restore_options({**defaults, **document.sidecar.get("options", {})})
            self.set_video(video, apply_to_preview=False)
            if media:
                self.set_media(media)
            else:
                self.waveform.set_data(data)
                self.cover.set_image(QImage.fromData(document.cover) if document.cover else None)
                self.detected.setText(f"Exported tempo grid · {document.song.get('bpm_string', document.song.get('bpm', ''))} BPM")
            self.open_document(document, data, video, self.audio_path)
            self.tabs.setCurrentIndex(1)
            self.mascot.set_state("idle")
            self.set_status(f"Opened {document.folder.name}")

        self.start_job("open", work, done)

    def open_document(self, document, data, video, source):
        self.document = document
        self.output_source = source
        self.preview.open(document, data, video)
        self.export_path.setText(str(document.folder))
        self.reveal.setEnabled(True)
        self.install_button.setEnabled(self.job is None)
        self.validate_button.setEnabled(self.job is None)
        self.update_convert()
        self.read_report()
        self.show_validation(backend.check_export(document.folder))

    def reload_document(self, difficulty=None):
        """Read the saved charts again, staying on the same difficulty and time."""
        preview = self.preview
        difficulty = difficulty or preview.difficulty_name
        position, data, section = preview.position, preview.data, preview.section.currentIndex()
        document = backend.Export(self.document.folder)
        video = self.video_path if self.output_source == self.audio_path else None
        self.open_document(document, data, video or document.video, self.output_source)
        preview.difficulty.setCurrentIndex(max(0, preview.difficulty.findData(difficulty)))
        preview.section.setCurrentIndex(section)
        preview.seek(position)

    def revert_edits(self):
        if not self.job and self.document:
            try:
                self.reload_document()
            except (OSError, ValueError, KeyError) as exc:
                self.set_status(str(exc))
            else:
                self.set_status("Unsaved edits discarded.")

    def regenerate_section(self, request):
        if self.job or not self.document:
            return
        document = self.document
        recorded = document.sidecar.get("source")
        source = Path(recorded) if recorded and Path(recorded).is_file() else self.audio_path
        if source is None or source == document.audio:
            self.set_status("Load the original audio in Song studio to regenerate a section.")
            self.mascot.set_state("sad")
            return
        section = self.preview.section.currentText()

        def work(progress, check):
            return backend.section_events(
                document, request["name"], source, request["style"], request["seed"], request["weights"],
                progress, check,
            )

        def done(events):
            if self.document is not document:
                return
            result = self.preview.apply_section(request, events)
            self.set_status(
                f"{request['name'].title()} · {section} · {result.removed} notes replaced by {result.added} · "
                f"{result.kept} of your edits kept · {result.skipped} skipped to fit · Save edits or Revert."
            )
            self.mascot.set_state("happy")

        self.start_job("regenerate", work, done)

    def read_report(self):
        for name, set_text in (("quality.md", self.report.setMarkdown), ("quality.json", self.report_json.setPlainText)):
            path = self.document.folder / name
            try:
                contents = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                contents = f"{name} is unavailable for this export."
            set_text(contents)
        try:
            self.show_scores(self.document.report)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            self.report_summary.setText(f"quality.json could not be read as scores · {exc}")
            fill(self.score_table, [])
            fill(self.candidate_table, [])
            self.update_candidate_button()

    def show_scores(self, report):
        document = self.document
        edited = {
            name for name, edits in document.sidecar.get("charts", {}).items()
            if edits.get("locked") or edits.get("deleted")
        }
        now = document.current_scores() if edited else {}
        rows = []
        for name, song in document.song["charts"].items():
            chart = report.get("charts", {}).get(name, {})
            rows.append((
                name.title(), number(song.get("stars")), number(chart.get("hit_times")),
                number(chart.get("average_nps"), "{:.2f}"), number(chart.get("holds")), number(chart.get("chords")),
                f"{chart.get('slides', '—')} ({chart.get('chains', '—')})",
                number(chart.get("evaluation", {}).get("officialness"), "{:.1f}"),
                number(now.get(name), "{:.1f}") if name in edited else "—",
            ))
        fill(self.score_table, rows)
        self.score_table.setColumnHidden(len(CHART_COLUMNS) - 1, not edited)
        self.report_summary.setText(
            f"Style {report.get('style', '—')} · seed {report.get('seed', '—')} · "
            f"{number(report.get('bpm'))} BPM · {report.get('separation', '—')}. "
            "Officialness is the distance to Mega Mix+ chart statistics on a 0–100 scale, not a game score."
            if report else "This export has no quality.json report."
        )
        candidates = report.get("extreme_candidates") or {}
        current = document.extreme_style
        ranked = sorted(candidates.items(), key=lambda item: -item[1]["selection_score"])
        fill(self.candidate_table, [
            (
                "★ default" if style == current else "", style, number(data.get("selection_score"), "{:.1f}"),
                number(data.get("evaluation", {}).get("officialness"), "{:.1f}"), number(data.get("stars")),
                number(data.get("average_nps"), "{:.2f}"), number(data.get("raw_onset_alignment"), "{:.0%}"),
                number(data.get("vocal_alignment"), "{:.0%}"), number(data.get("vocal_coverage"), "{:.0%}"),
                "/".join(str(data.get("evaluation", {}).get("playability", {}).get(key, 0)) for key in
                         ("target_overlaps", "approach_conflicts", "chain_target_overlaps")),
            )
            for style, data in ranked
        ])
        self.candidate_table.setVisible(bool(ranked))
        self.candidate_button.setVisible(bool(ranked))
        self.candidate_hint.setText(
            "Choosing a candidate replaces the Extreme chart only. The previous chart is kept as a .bak file."
            if ranked else
            "No comparison. Generate with style auto and Extreme selected on a song of 24 s or more."
        )
        self.update_candidate_button()

    def selected_candidate(self):
        rows = self.candidate_table.selectionModel().selectedRows()
        return self.candidate_table.item(rows[0].row(), 1).text() if rows else None

    def update_candidate_button(self):
        style = self.selected_candidate()
        self.candidate_button.setEnabled(bool(
            not self.job and self.document and style and style != self.document.extreme_style
        ))

    def use_candidate(self):
        style = self.selected_candidate()
        if self.job or not self.document or not style:
            return
        if self.document.dirty:
            self.set_status("Save or revert your chart edits before changing the Extreme chart.")
            return
        chart = self.document.charts.get("extreme")
        if chart and any(chart.edits().values()) and QMessageBox.question(
            self, "Replace your edited Extreme chart?",
            "Your saved Extreme edits will be replaced. The current chart is kept as extreme.json.bak.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            backend.apply_candidate(self.document.folder, style)
            self.reload_document("extreme")
        except (OSError, ValueError, KeyError) as exc:
            self.set_status(str(exc))
            self.mascot.set_state("sad")
        else:
            self.set_status(f"Extreme is now the {style} candidate · Convert again to refresh other packages.")
            self.mascot.set_state("happy")

    def reveal_export(self):
        if self.document:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.document.folder.resolve())))

    def update_convert(self, _index=None):
        key = self.convert_format.currentData()
        self.convert_button.setEnabled(bool(key != "heartbeat" and self.document and not self.job))
        self.format_hint.setText({
            "heartbeat": "Every export folder is a Project Heartbeat song, the verified format. Install copies it.",
            "megamix": "EXPERIMENTAL · Game loading is unverified. Install the package with the CLI.",
            "ppd": "EXPERIMENTAL · Game loading is unverified. Copy the score folders into PPD's songs directory.",
        }[key])

    def convert_export(self):
        key = self.convert_format.currentData()
        if self.job or not self.document or key == "heartbeat":
            return
        if self.document.dirty:
            self.set_status("Save your edits before converting this export.")
            return
        folder = self.document.folder

        def done(result):
            lines = [f"EXPERIMENTAL package · {result.path}"]
            lines.extend(f"Warning · {warning}" for warning in result.warnings)
            self.validation.setPlainText("\n".join(lines))
            self.set_status(f"EXPERIMENTAL package written to {result.path}")
            self.mascot.set_state("happy")

        self.start_job("convert", lambda _progress, _check: backend.convert_export(folder, key), done)

    def show_validation(self, result):
        lines = ["Valid Project Heartbeat export." if result.valid else "Validation failed."]
        lines.extend(f"Error · {error}" for error in result.errors)
        lines.extend(f"Warning · {warning}" for warning in result.warnings)
        self.validation.setPlainText("\n".join(lines))

    def validate_export(self):
        if self.document and not self.job:
            self.show_validation(backend.check_export(self.document.folder))
            self.set_status("Validation complete · See Export & report.")

    def edits_saved(self):
        result = backend.check_export(self.document.folder)
        if result.valid:
            self.set_status("Chart edits saved · Previous chart and song JSON kept as .bak files.")
        else:
            self.set_status(
                f"Saved, but validation found {len(result.errors)} problem(s), so Install will refuse · "
                f"{result.errors[0]}"
            )
            self.mascot.set_state("sad")
        self.read_report()
        self.show_validation(result)

    def browse_library(self):
        path = QFileDialog.getExistingDirectory(self, "Choose Project Heartbeat data folder", self.data_root.text())
        if path:
            self.data_root.setText(path)
            self.refresh_installed()

    def library_root(self):
        return Path(self.data_root.text()).expanduser() if self.data_root.text().strip() else backend.data_directory()

    def refresh_installed(self):
        root = self.library_root()
        self.settings.setValue("heartbeat", str(root))
        self.installed.clear()
        self.installed.addItems(backend.installed_songs(root))

    def install_export(self):
        if self.job or not self.document:
            return
        if self.document.dirty:
            self.set_status("Save your edits before installing this export.")
            return
        folder, root = self.document.folder, self.library_root()
        target = root / "editor_songs" / folder.name
        if target.resolve() == folder.resolve():
            self.set_status("This song is already open from the Project Heartbeat library.")
            return
        force = target.exists()
        if force and QMessageBox.question(
            self, "Replace installed files?", f"Overwrite the matching files in\n{target}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return

        def done(path):
            self.refresh_installed()
            self.mascot.set_state("happy")
            self.set_status(f"Installed to {path}")

        self.start_job("install", lambda _progress, _check: backend.install(folder, root, force=force), done)

    def remove_installed(self):
        item = self.installed.currentItem()
        if self.job or item is None:
            return
        name, root = item.text(), self.library_root()
        if QMessageBox.question(
            self, "Uninstall from Project Heartbeat?", f"Remove installed files for {name}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return

        def done(preserved):
            self.refresh_installed()
            extra = f" · Preserved modified files: {', '.join(preserved)}" if preserved else ""
            self.set_status(f"Uninstalled {name}{extra}")

        self.start_job("uninstall", lambda _progress, _check: backend.uninstall(name, root), done)

    def detect_steam(self):
        try:
            paths = backend.detect_installs().get("Project Heartbeat", [])
        except (OSError, ValueError) as exc:
            self.set_status(f"Steam discovery failed · {exc}")
        else:
            self.set_status(f"Project Heartbeat · {', '.join(map(str, paths))}" if paths
                            else "Project Heartbeat was not found in Steam libraries.")

    def browse_batch(self):
        if self.job:
            return
        path = QFileDialog.getExistingDirectory(self, "Choose a batch audio folder")
        if path:
            try:
                self.set_batch(Path(path))
            except OSError as exc:
                self.set_status(str(exc))

    def set_batch(self, folder):
        self.queue = sorted(path for path in folder.iterdir()
                            if path.is_file() and path.suffix.lower() in backend.AUDIO_EXTENSIONS)
        self.queue_list.clear()
        self.queue_list.addItems([path.name for path in self.queue])
        self.batch_button.setEnabled(bool(self.queue))
        self.set_status(f"{len(self.queue)} audio files queued")

    def generate_batch(self):
        if self.job or not self.queue:
            return
        try:
            options, output = self.options(), self.output_directory()
        except ValueError as exc:
            self.set_status(str(exc))
            return
        queue = tuple(self.queue)

        def work(progress, check):
            results = []
            for index, path in enumerate(queue):
                entry = replace(options, title=path.stem)

                def step(value, message, state):
                    progress((index * 100 + value) // len(queue), f"{index + 1}/{len(queue)} · {message}", state)

                try:
                    check()
                    result = backend.generate(path, output, entry, step, check)
                except backend.Cancelled:
                    return results, True
                except Exception as exc:
                    results.append((path, entry, None, str(exc)))
                else:
                    results.append((path, entry, result.folder, ""))
            return results, False

        def done(result):
            rows, cancelled = result
            for index, (source, entry, folder, error) in enumerate(rows):
                item = self.queue_list.item(index)
                if folder:
                    self.record(folder, source, None, entry)
                    item.setText(f"{source.name} · Done")
                else:
                    item.setText(f"{source.name} · Failed")
                    item.setToolTip(error)
            if cancelled:
                for index in range(len(rows), len(queue)):
                    self.queue_list.item(index).setText(f"{queue[index].name} · Cancelled")
            failures = sum(bool(error) for _, _, _, error in rows)
            prefix = "Batch cancelled" if cancelled else "Batch complete"
            self.set_status(f"{prefix} · {len(rows) - failures} exported · {failures} failed")
            self.mascot.set_state("sad" if failures else ("idle" if cancelled else "happy"))

        self.start_job("batch", work, done)

    def read_history(self):
        try:
            value = json.loads(self.settings.value("history", "[]", type=str))
        except ValueError:
            return []
        return value if isinstance(value, list) else []

    def record(self, folder, source, video, options):
        entry = {
            "folder": str(folder.resolve()), "source": str(source.resolve()),
            "video": str(video.resolve()) if video else None, "options": asdict(options),
        }
        self.history.insert(0, entry)
        self.settings.setValue("history", json.dumps(self.history, ensure_ascii=False))
        self.settings.sync()
        self.refresh_history()

    def refresh_history(self):
        self.history_list.clear()
        for entry in self.history:
            self.history_list.addItem(list_item(entry["options"]["title"], entry, entry["folder"]))

    def show_history_settings(self, current, _previous):
        if current is None:
            self.history_settings.clear()
        else:
            entry = current.data(FILE_ROLE)
            self.history_settings.setPlainText(entry["folder"] + "\n\n" + json.dumps(
                entry["options"], indent=2, ensure_ascii=False,
            ))

    def reopen_history(self):
        item = self.history_list.currentItem()
        if item:
            entry = item.data(FILE_ROLE)
            self.load_export(Path(entry["folder"]), history=entry)

    def refresh_cache(self):
        self.cache_list.clear()
        total = 0
        for entry in backend.cache_entries():
            try:
                size = entry.stat().st_size
            except OSError:
                continue
            total += size
            self.cache_list.addItem(f"{entry.name} · {size:,} bytes")
        self.cache_summary.setText(f"{self.cache_list.count()} analyses · {total / 1048576:.1f} MiB")

    def clear_cache(self):
        if self.job or not self.cache_list.count():
            return
        if QMessageBox.question(
            self, "Clear analysis cache?", "Remove all cached audio analyses?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            try:
                removed = backend.clear_cache()
            except OSError as exc:
                self.set_status(str(exc))
            else:
                self.set_status(f"Cleared {removed} cached analyses")
            self.refresh_cache()

    def start_job(self, operation, action, callback):
        self.operation, self.success = operation, callback
        self.job = Job(action, self)
        self.job.progress.connect(self.job_progress)
        self.job.succeeded.connect(self.job_succeeded)
        self.job.failed.connect(self.job_failed)
        self.job.cancelled.connect(self.job_cancelled)
        self.job.finished.connect(self.job_finished)
        self.set_controls_busy(True)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.cancel.setVisible(operation in CANCELLABLE)
        self.cancel.setEnabled(True)
        self.cancel.setText("Cancel job")
        self.set_status("Starting…")
        self.mascot.set_state("working")
        self.job.start()

    def set_controls_busy(self, busy):
        self.generate_button.setEnabled(not busy and self.audio_path is not None)
        self.apply_timing.setEnabled(not busy and self.audio_path is not None)
        self.batch_button.setEnabled(not busy and bool(self.queue))
        self.audio_button.setEnabled(not busy)
        self.cache_clear.setEnabled(not busy)
        self.install_button.setEnabled(not busy and self.document is not None)
        self.validate_button.setEnabled(not busy and self.document is not None)
        self.preview.setEnabled(not busy or self.operation not in LOCKS_PREVIEW)
        self.update_convert()
        self.update_candidate_button()

    def cancel_job(self):
        if self.job:
            self.job.requestInterruption()
            self.cancel.setText("Cancelling…")
            self.cancel.setEnabled(False)
            self.set_status("Cancelling after the current step finishes…")

    @Slot(int, str, str)
    def job_progress(self, value, message, state):
        if self.job and self.job.isInterruptionRequested():
            return
        if value == 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(value)
        self.set_status(message)
        if state != self.mascot.state:
            self.mascot.set_state(state)

    @Slot(object)
    def job_succeeded(self, result):
        try:
            self.success(result)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            self.job_failed(str(exc))

    @Slot(str)
    def job_failed(self, message):
        self.set_status(message)
        self.mascot.set_state("sad")
        if self.operation == "analysis" and self.media is None:
            self.detected.setText("Audio analysis failed")

    @Slot()
    def job_cancelled(self):
        self.set_status("Job cancelled.")
        if self.operation == "analysis" and self.media is None:
            self.detected.setText("Audio analysis cancelled")
        self.mascot.set_state("idle")

    @Slot()
    def job_finished(self):
        self.job.deleteLater()
        self.job = self.operation = self.success = None
        self.progress.hide()
        self.cancel.hide()
        self.set_controls_busy(False)
        self.refresh_cache()
        if self.closing:
            self.close()

    def closeEvent(self, event):
        if self.job:
            self.closing = True
            if self.operation in CANCELLABLE:
                self.cancel_job()
            event.ignore()
        elif self.confirm_discard():
            self.tap_page.shutdown()
            self.preview.audio.stop()
            self.preview.video.stop()
            event.accept()
        else:
            self.closing = False
            event.ignore()

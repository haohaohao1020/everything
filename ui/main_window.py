import os
import sys
import datetime
import time
from typing import List, Optional
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLineEdit,
    QPushButton, QLabel, QStatusBar, QProgressBar, QTreeWidget,
    QTreeWidgetItem, QHeaderView, QComboBox, QToolButton, QMenu,
    QMessageBox, QCompleter, QSystemTrayIcon, QStyle, QAbstractItemView
)
from PySide6.QtCore import Qt, QTimer, QThread, Signal, QSize, QMimeData, QEvent
from PySide6.QtGui import QIcon, QKeySequence, QAction, QCursor, QFont, QBrush, QColor, QDrag

from config.config_manager import ConfigManager
from core.indexer import FileIndexer, FileEntry, IndexStatus, IndexProgress
from core.search_engine import SearchEngine, SearchResult, SearchOptions, SearchType, FileCategory
from ui.context_menu import ContextMenu
from ui.settings_dialog import SettingsDialog


class SearchWorker(QThread):
    search_complete = Signal(object)

    def __init__(self, engine: SearchEngine, keyword: str, options: SearchOptions):
        super().__init__()
        self.engine = engine
        self.keyword = keyword
        self.options = options

    def run(self):
        result = self.engine.search_sync(self.keyword, self.options)
        self.search_complete.emit(result)


class ResultTreeWidget(QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        
    def startDrag(self, supportedActions):
        items = self.selectedItems()
        if not items:
            return
            
        entries = []
        for item in items:
            entry = item.data(0, Qt.UserRole)
            if entry:
                entries.append(entry)
        
        if entries:
            mime_data = ContextMenu.create_mime_data(entries)
            drag = QDrag(self)
            drag.setMimeData(mime_data)
            drag.exec(Qt.CopyAction)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.config = ConfigManager()
        self.indexer = FileIndexer()
        self.search_engine = SearchEngine(self.indexer)
        
        self._current_results: List[FileEntry] = []
        self._search_timer = QTimer()
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._perform_search)
        
        self._sort_column = 0
        self._sort_order = Qt.AscendingOrder
        
        self._search_worker: Optional[SearchWorker] = None
        
        self._init_ui()
        self._init_connections()
        self._load_window_state()
        self._init_index()
        
        self.setWindowTitle("极速搜索 - Everything")
        self.setMinimumSize(600, 400)

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)
        
        top_layout = QHBoxLayout()
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索文件或文件夹...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFont(QFont("Microsoft YaHei", 10))
        
        self.category_combo = QComboBox()
        self.category_combo.addItem("全部类型", FileCategory.ALL.value)
        self.category_combo.addItem("文档", FileCategory.DOCUMENT.value)
        self.category_combo.addItem("图片", FileCategory.IMAGE.value)
        self.category_combo.addItem("视频", FileCategory.VIDEO.value)
        self.category_combo.addItem("音频", FileCategory.AUDIO.value)
        self.category_combo.addItem("程序", FileCategory.PROGRAM.value)
        self.category_combo.addItem("压缩包", FileCategory.ARCHIVE.value)
        self.category_combo.addItem("文件夹", FileCategory.FOLDER.value)
        self.category_combo.setFixedWidth(100)
        
        self.btn_refresh = QToolButton()
        self.btn_refresh.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        self.btn_refresh.setText("刷新索引")
        self.btn_refresh.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        
        self.btn_rebuild = QToolButton()
        self.btn_rebuild.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogResetButton))
        self.btn_rebuild.setText("重建索引")
        self.btn_rebuild.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        
        self.btn_settings = QToolButton()
        self.btn_settings.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView))
        self.btn_settings.setText("设置")
        self.btn_settings.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        
        self.btn_clear = QToolButton()
        self.btn_clear.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_LineEditClearButton))
        self.btn_clear.setText("清空")
        self.btn_clear.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        
        top_layout.addWidget(QLabel("搜索:"))
        top_layout.addWidget(self.search_input, 1)
        top_layout.addWidget(self.category_combo)
        top_layout.addWidget(self.btn_refresh)
        top_layout.addWidget(self.btn_rebuild)
        top_layout.addWidget(self.btn_settings)
        top_layout.addWidget(self.btn_clear)
        
        main_layout.addLayout(top_layout)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMaximumHeight(12)
        main_layout.addWidget(self.progress_bar)
        
        self.result_tree = ResultTreeWidget()
        self.result_tree.setColumnCount(6)
        self.result_tree.setHeaderLabels(["名称", "路径", "大小", "修改时间", "类型", "后缀"])
        self.result_tree.setAlternatingRowColors(True)
        self.result_tree.setUniformRowHeights(True)
        
        header = self.result_tree.header()
        header.setSectionResizeMode(0, QHeaderView.Interactive)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        
        self.result_tree.setColumnWidth(0, 250)
        
        main_layout.addWidget(self.result_tree, 1)
        
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        
        self.lbl_status = QLabel("就绪")
        self.lbl_result_count = QLabel("0 个对象")
        self.lbl_search_time = QLabel("")
        self.lbl_index_status = QLabel("索引: 0 个文件")
        
        self.status_bar.addWidget(self.lbl_status, 1)
        self.status_bar.addPermanentWidget(self.lbl_result_count)
        self.status_bar.addPermanentWidget(self.lbl_search_time)
        self.status_bar.addPermanentWidget(self.lbl_index_status)
        
        self._init_completer()
        self._init_context_menu()
        self._init_tray_icon()

    def _init_connections(self):
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.search_input.returnPressed.connect(self._on_search_return_pressed)
        self.category_combo.currentIndexChanged.connect(self._on_category_changed)
        
        self.btn_refresh.clicked.connect(self._on_refresh_index)
        self.btn_rebuild.clicked.connect(self._on_rebuild_index)
        self.btn_settings.clicked.connect(self._on_settings)
        self.btn_clear.clicked.connect(self._on_clear_search)
        
        self.result_tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.result_tree.header().sectionClicked.connect(self._on_header_clicked)
        self.result_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.result_tree.customContextMenuRequested.connect(self._on_context_menu)
        
        self.result_tree.installEventFilter(self)
        
        self.indexer.add_progress_callback(self._on_index_progress)
        self.search_engine.add_result_callback(self._on_search_result)
        
        self._update_index_status()

    def _init_completer(self):
        self.completer = QCompleter(self.config.search_history, self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.search_input.setCompleter(self.completer)

    def _init_context_menu(self):
        self.context_menu = ContextMenu(self)
        self.context_menu.open_requested.connect(self._on_open_file)
        self.context_menu.open_path_requested.connect(self._on_open_path)
        self.context_menu.copy_path_requested.connect(self._on_copy_path)
        self.context_menu.rename_requested.connect(self._on_rename)
        self.context_menu.delete_requested.connect(self._on_delete)
        self.context_menu.properties_requested.connect(self._on_properties)

    def _init_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView))
        self.tray_icon.setToolTip("极速搜索")
        
        tray_menu = QMenu()
        action_show = QAction("显示主窗口", self)
        action_show.triggered.connect(self.showNormal)
        action_quit = QAction("退出", self)
        action_quit.triggered.connect(self.close)
        tray_menu.addAction(action_show)
        tray_menu.addSeparator()
        tray_menu.addAction(action_quit)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _init_index(self):
        if self.indexer.load_saved_index():
            self._update_index_status()
            self.lbl_status.setText("已加载缓存索引")
        
        if self.config.get("index.auto_index_on_startup", True):
            QTimer.singleShot(1000, self._on_refresh_index)

    def _load_window_state(self):
        width = self.config.get("window.width", 1000)
        height = self.config.get("window.height", 700)
        x = self.config.get("window.x", 100)
        y = self.config.get("window.y", 100)
        
        self.resize(width, height)
        self.move(x, y)
        
        if self.config.get("window.always_on_top", False):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            self.show()

    def _save_window_state(self):
        self.config.set("window.width", self.width())
        self.config.set("window.height", self.height())
        self.config.set("window.x", self.x())
        self.config.set("window.y", self.y())

    def _on_search_text_changed(self, text: str):
        self._search_timer.start()

    def _on_search_return_pressed(self):
        keyword = self.search_input.text().strip()
        if keyword:
            self.config.add_history(keyword)
            self._init_completer()
        self._perform_search()

    def _perform_search(self):
        keyword = self.search_input.text().strip()
        
        category_value = self.category_combo.currentData()
        category = FileCategory(category_value) if category_value else FileCategory.ALL
        
        options = SearchOptions(
            match_case=self.config.get("search.match_case", False),
            match_whole_word=self.config.get("search.match_whole_word", False),
            match_path=self.config.get("search.match_path", False),
            category=category,
            result_limit=self.config.get("ui.result_limit", 10000)
        )
        
        keyword, parsed_options = SearchEngine.parse_search_query(keyword)
        if parsed_options.include_extensions:
            options.include_extensions = parsed_options.include_extensions
        if parsed_options.exclude_extensions:
            options.exclude_extensions = parsed_options.exclude_extensions
        if parsed_options.only_folders:
            options.only_folders = True
        if parsed_options.only_files:
            options.only_files = True
        if parsed_options.match_path:
            options.match_path = True
        if parsed_options.match_case:
            options.match_case = True
        if parsed_options.search_type != SearchType.FUZZY:
            options.search_type = parsed_options.search_type
        if parsed_options.min_size is not None:
            options.min_size = parsed_options.min_size
        if parsed_options.max_size is not None:
            options.max_size = parsed_options.max_size
        if parsed_options.category != FileCategory.ALL:
            options.category = parsed_options.category
        
        self.lbl_status.setText("搜索中...")
        
        if self._search_worker and self._search_worker.isRunning():
            self.search_engine.stop_search()
            self._search_worker.requestInterruption()
            self._search_worker.wait(100)
        
        self._search_worker = SearchWorker(self.search_engine, keyword, options)
        self._search_worker.search_complete.connect(self._on_search_result)
        self._search_worker.start()

    def _on_search_result(self, result: SearchResult):
        self._current_results = result.entries
        self._update_result_list()
        
        if result.search_time > 0:
            self.lbl_search_time.setText(f"耗时: {result.search_time * 1000:.1f} ms")
        else:
            self.lbl_search_time.setText("")
        
        self.lbl_result_count.setText(f"{result.total_count} 个对象")
        
        if result.keyword:
            self.lbl_status.setText(f"搜索完成: {result.keyword}")
        else:
            self.lbl_status.setText("就绪")

    def _update_result_list(self):
        self.result_tree.setUpdatesEnabled(False)
        self.result_tree.clear()
        
        entries = sorted(
            self._current_results,
            key=self._get_sort_key,
            reverse=(self._sort_order == Qt.DescendingOrder)
        )
        
        display_limit = min(2000, len(entries))
        dir_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        file_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        folder_color = QBrush(QColor("#0066CC"))
        
        items = []
        for i in range(display_limit):
            entry = entries[i]
            item = QTreeWidgetItem()
            item.setText(0, entry.name)
            item.setText(1, entry.path)
            item.setText(2, self._format_size(entry.size) if not entry.is_dir else "")
            item.setText(3, self._format_time(entry.modified_time))
            item.setText(4, "文件夹" if entry.is_dir else self._get_file_type(entry.extension))
            item.setText(5, entry.extension)
            
            if entry.is_dir:
                item.setIcon(0, dir_icon)
                item.setForeground(0, folder_color)
            else:
                item.setIcon(0, file_icon)
            
            item.setData(0, Qt.UserRole, entry)
            items.append(item)
        
        if items:
            self.result_tree.addTopLevelItems(items)
        
        if display_limit < len(entries):
            status_item = QTreeWidgetItem()
            status_item.setText(0, f"... 还有 {len(entries) - display_limit} 条结果")
            status_item.setFirstColumnSpanned(True)
            status_item.setForeground(0, QBrush(QColor("#888888")))
            self.result_tree.addTopLevelItem(status_item)
        
        self.result_tree.setUpdatesEnabled(True)

    def _get_sort_key(self, entry: FileEntry):
        if self._sort_column == 0:
            return entry.name.lower()
        elif self._sort_column == 1:
            return entry.path.lower()
        elif self._sort_column == 2:
            return entry.size
        elif self._sort_column == 3:
            return entry.modified_time
        elif self._sort_column == 4:
            return "文件夹" if entry.is_dir else self._get_file_type(entry.extension)
        elif self._sort_column == 5:
            return entry.extension
        return entry.name.lower()

    def _on_header_clicked(self, column: int):
        if self._sort_column == column:
            self._sort_order = Qt.DescendingOrder if self._sort_order == Qt.AscendingOrder else Qt.AscendingOrder
        else:
            self._sort_column = column
            self._sort_order = Qt.AscendingOrder
        
        self.result_tree.header().setSortIndicator(column, self._sort_order)
        self._update_result_list()

    def _on_category_changed(self, index: int):
        if self.search_input.text():
            self._perform_search()

    def _on_refresh_index(self):
        if self.indexer.is_running():
            QMessageBox.information(self, "提示", "索引正在进行中...")
            return
        
        self.lbl_status.setText("开始索引...")
        self.progress_bar.setVisible(True)
        self.indexer.start_index(rebuild=False)

    def _on_rebuild_index(self):
        reply = QMessageBox.question(
            self, "确认", "确定要重建全量索引吗？这可能需要一些时间。",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            if self.indexer.is_running():
                self.indexer.stop_index()
            self.lbl_status.setText("开始重建索引...")
            self.progress_bar.setVisible(True)
            self.indexer.start_index(rebuild=True)

    def _on_settings(self):
        dialog = SettingsDialog(self.indexer, self)
        if dialog.exec():
            always_on_top = self.config.get("window.always_on_top", False)
            self.setWindowFlag(Qt.WindowStaysOnTopHint, always_on_top)
            self.show()

    def _on_clear_search(self):
        self.search_input.clear()
        self._current_results.clear()
        self._update_result_list()

    def _on_index_progress(self, progress: IndexProgress):
        QTimer.singleShot(0, lambda: self._update_index_progress(progress))

    def _update_index_progress(self, progress: IndexProgress):
        if progress.status == IndexStatus.SCANNING:
            self.lbl_status.setText(f"索引中: {progress.current_drive} {progress.current_path[:50]}...")
            self.progress_bar.setMaximum(progress.total_files if progress.total_files > 0 else 0)
            self.progress_bar.setValue(progress.indexed_files)
        elif progress.status == IndexStatus.BUILDING:
            self.lbl_status.setText("构建索引中...")
        elif progress.status == IndexStatus.SAVING:
            self.lbl_status.setText("保存索引中...")
        elif progress.status == IndexStatus.PAUSED:
            self.lbl_status.setText("索引已暂停")
        elif progress.status == IndexStatus.ERROR:
            self.lbl_status.setText(f"索引错误: {progress.error_message}")
            self.progress_bar.setVisible(False)
        elif progress.status == IndexStatus.IDLE:
            self.lbl_status.setText("索引完成")
            self.progress_bar.setVisible(False)
            self.search_engine.refresh_index_cache()
        
        self._update_index_status()

    def _update_index_status(self):
        count = self.indexer.get_index_count()
        self.lbl_index_status.setText(f"索引: {count:,} 个文件")

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int):
        entry = item.data(0, Qt.UserRole)
        if entry:
            self._on_open_file(entry.path)

    def _on_context_menu(self, pos):
        items = self.result_tree.selectedItems()
        entries = []
        for item in items:
            entry = item.data(0, Qt.UserRole)
            if entry:
                entries.append(entry)
        
        if entries:
            self.context_menu.set_selected_entries(entries)
            self.context_menu.exec(QCursor.pos())

    def eventFilter(self, obj, event):
        if obj == self.result_tree and event.type() == QEvent.Type.KeyPress:
            return self._handle_tree_key_press(event)
        return super().eventFilter(obj, event)

    def _handle_tree_key_press(self, event):
        if event.key() == Qt.Key_Delete:
            self._delete_selected()
            return True
        elif event.matches(QKeySequence.Copy):
            self._copy_selected_paths()
            return True
        elif event.matches(QKeySequence.SelectAll):
            self.result_tree.selectAll()
            return True
        elif event.key() == Qt.Key_Escape:
            self.search_input.clear()
            return True
        elif event.key() == Qt.Key_Enter or event.key() == Qt.Key_Return:
            items = self.result_tree.selectedItems()
            if items:
                entry = items[0].data(0, Qt.UserRole)
                if entry:
                    self._on_open_file(entry.path)
            return True
        return False

    def _delete_selected(self):
        items = self.result_tree.selectedItems()
        if not items:
            return
        
        reply = QMessageBox.question(
            self, "确认删除", f"确定要删除选中的 {len(items)} 项吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            for item in items:
                entry = item.data(0, Qt.UserRole)
                if entry:
                    try:
                        if entry.is_dir:
                            import shutil
                            shutil.rmtree(entry.path)
                        else:
                            os.remove(entry.path)
                    except Exception as e:
                        QMessageBox.warning(self, "删除失败", f"无法删除 {entry.name}:\n{str(e)}")

    def _copy_selected_paths(self):
        items = self.result_tree.selectedItems()
        if items:
            paths = []
            for item in items:
                entry = item.data(0, Qt.UserRole)
                if entry:
                    paths.append(entry.path)
            if paths:
                from PySide6.QtWidgets import QApplication
                QApplication.clipboard().setText("\n".join(paths))

    def _on_open_file(self, path: str):
        ContextMenu.open_file(path)

    def _on_open_path(self, path: str):
        ContextMenu.open_folder(path)

    def _on_copy_path(self, path: str):
        pass

    def _on_rename(self, path: str):
        QMessageBox.information(self, "提示", "请在资源管理器中重命名文件")

    def _on_delete(self, path: str):
        self._delete_selected()

    def _on_properties(self, path: str):
        pass

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self.showNormal()
                self.activateWindow()

    def closeEvent(self, event):
        self._save_window_state()
        
        if self.config.get("general.minimize_to_tray", True):
            if self.tray_icon.isVisible():
                event.ignore()
                self.hide()
                if self.config.get("general.show_notifications", True):
                    self.tray_icon.showMessage(
                        "极速搜索",
                        "程序已最小化到系统托盘",
                        QSystemTrayIcon.Information,
                        2000
                    )
                return
        
        if self.indexer.is_running():
            self.indexer.stop_index()
        
        if self._search_worker and self._search_worker.isRunning():
            self._search_worker.terminate()
        
        self.tray_icon.hide()
        event.accept()

    @staticmethod
    def _format_size(size: int) -> str:
        return ContextMenu.format_size(size)

    @staticmethod
    def _format_time(timestamp: float) -> str:
        try:
            dt = datetime.datetime.fromtimestamp(timestamp)
            return dt.strftime("%Y-%m-%d %H:%M")
        except:
            return ""

    @staticmethod
    def _get_file_type(extension: str) -> str:
        ext = extension.lower()
        type_map = {
            ".doc": "Word文档", ".docx": "Word文档",
            ".xls": "Excel表格", ".xlsx": "Excel表格",
            ".ppt": "PowerPoint", ".pptx": "PowerPoint",
            ".pdf": "PDF文档",
            ".txt": "文本文件", ".md": "Markdown",
            ".jpg": "JPEG图片", ".jpeg": "JPEG图片",
            ".png": "PNG图片", ".gif": "GIF图片",
            ".bmp": "BMP图片", ".webp": "WebP图片",
            ".mp4": "MP4视频", ".avi": "AVI视频",
            ".mkv": "MKV视频", ".mov": "MOV视频",
            ".mp3": "MP3音频", ".wav": "WAV音频",
            ".flac": "FLAC音频", ".aac": "AAC音频",
            ".zip": "ZIP压缩", ".rar": "RAR压缩",
            ".7z": "7z压缩", ".tar": "TAR归档",
            ".gz": "GZ压缩", ".bz2": "BZ2压缩",
            ".exe": "可执行程序", ".msi": "安装包",
            ".bat": "批处理", ".sh": "Shell脚本",
            ".py": "Python脚本", ".js": "JavaScript",
            ".html": "HTML网页", ".htm": "HTML网页",
            ".css": "CSS样式", ".json": "JSON数据",
            ".xml": "XML数据", ".csv": "CSV表格",
        }
        return type_map.get(ext, ext[1:].upper() + "文件" if ext else "文件")

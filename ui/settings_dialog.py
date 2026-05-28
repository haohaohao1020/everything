import sys
from typing import List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget,
    QLabel, QCheckBox, QPushButton, QLineEdit, QListWidget,
    QListWidgetItem, QSpinBox, QComboBox, QMessageBox, QGroupBox,
    QFormLayout, QDialogButtonBox, QTextEdit
)
from PySide6.QtCore import Qt

from config.config_manager import ConfigManager
from core.indexer import FileIndexer


class SettingsDialog(QDialog):
    def __init__(self, indexer: FileIndexer, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.resize(600, 500)
        self.config = ConfigManager()
        self.indexer = indexer
        self._create_ui()
        self._load_settings()

    def _create_ui(self):
        layout = QVBoxLayout(self)
        
        self.tabs = QTabWidget()
        self._create_general_tab()
        self._create_index_tab()
        self._create_search_tab()
        self._create_exclude_tab()
        self.tabs.addTab(self.general_tab, "常规")
        self.tabs.addTab(self.index_tab, "索引")
        self.tabs.addTab(self.search_tab, "搜索")
        self.tabs.addTab(self.exclude_tab, "排除")
        
        layout.addWidget(self.tabs)
        
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply,
            self
        )
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.button(QDialogButtonBox.Apply).setText("应用")
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self._on_apply)
        
        layout.addWidget(buttons)

    def _create_general_tab(self):
        self.general_tab = QWidget()
        layout = QVBoxLayout(self.general_tab)
        
        startup_group = QGroupBox("启动设置")
        startup_layout = QVBoxLayout(startup_group)
        
        self.chk_auto_start = QCheckBox("开机自启")
        self.chk_minimize_tray = QCheckBox("最小化到系统托盘")
        self.chk_show_notifications = QCheckBox("显示通知提示")
        
        startup_layout.addWidget(self.chk_auto_start)
        startup_layout.addWidget(self.chk_minimize_tray)
        startup_layout.addWidget(self.chk_show_notifications)
        
        window_group = QGroupBox("窗口设置")
        window_layout = QVBoxLayout(window_group)
        
        self.chk_always_on_top = QCheckBox("窗口置顶")
        
        window_layout.addWidget(self.chk_always_on_top)
        
        data_group = QGroupBox("数据管理")
        data_layout = QVBoxLayout(data_group)
        
        btn_clear_history = QPushButton("清空搜索历史")
        btn_clear_history.clicked.connect(self._clear_history)
        
        btn_clear_index = QPushButton("清空索引缓存")
        btn_clear_index.clicked.connect(self._clear_index)
        
        btn_reset_settings = QPushButton("恢复默认设置")
        btn_reset_settings.clicked.connect(self._reset_settings)
        
        data_layout.addWidget(btn_clear_history)
        data_layout.addWidget(btn_clear_index)
        data_layout.addWidget(btn_reset_settings)
        
        layout.addWidget(startup_group)
        layout.addWidget(window_group)
        layout.addWidget(data_group)
        layout.addStretch()

    def _create_index_tab(self):
        self.index_tab = QWidget()
        layout = QVBoxLayout(self.index_tab)
        
        index_group = QGroupBox("索引设置")
        index_layout = QFormLayout(index_group)
        
        self.chk_auto_index = QCheckBox("启动时自动索引")
        self.chk_incremental = QCheckBox("使用增量更新")
        
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(5, 120)
        self.spin_interval.setSuffix(" 分钟")
        
        index_layout.addRow(self.chk_auto_index)
        index_layout.addRow(self.chk_incremental)
        index_layout.addRow("自动更新间隔:", self.spin_interval)
        
        drive_group = QGroupBox("可用盘符")
        drive_layout = QVBoxLayout(drive_group)
        
        self.drive_list = QListWidget()
        self.drive_list.setSelectionMode(QListWidget.MultiSelection)
        self._refresh_drive_list()
        
        btn_refresh_drives = QPushButton("刷新盘符列表")
        btn_refresh_drives.clicked.connect(self._refresh_drive_list)
        
        drive_layout.addWidget(self.drive_list)
        drive_layout.addWidget(btn_refresh_drives)
        
        layout.addWidget(index_group)
        layout.addWidget(drive_group)

    def _create_search_tab(self):
        self.search_tab = QWidget()
        layout = QVBoxLayout(self.search_tab)
        
        search_group = QGroupBox("搜索设置")
        search_layout = QFormLayout(search_group)
        
        self.cmb_search_type = QComboBox()
        self.cmb_search_type.addItem("模糊匹配", "fuzzy")
        self.cmb_search_type.addItem("前缀匹配", "prefix")
        self.cmb_search_type.addItem("后缀匹配", "suffix")
        self.cmb_search_type.addItem("完全匹配", "exact")
        self.cmb_search_type.addItem("通配符匹配", "wildcard")
        self.cmb_search_type.addItem("正则表达式", "regex")
        
        self.chk_match_case = QCheckBox("区分大小写")
        self.chk_match_whole_word = QCheckBox("全词匹配")
        self.chk_match_path = QCheckBox("匹配完整路径")
        
        self.spin_result_limit = QSpinBox()
        self.spin_result_limit.setRange(100, 100000)
        self.spin_result_limit.setSingleStep(100)
        
        search_layout.addRow("默认搜索类型:", self.cmb_search_type)
        search_layout.addRow(self.chk_match_case)
        search_layout.addRow(self.chk_match_whole_word)
        search_layout.addRow(self.chk_match_path)
        search_layout.addRow("最大搜索结果数:", self.spin_result_limit)
        
        layout.addWidget(search_group)
        layout.addStretch()

    def _create_exclude_tab(self):
        self.exclude_tab = QWidget()
        layout = QVBoxLayout(self.exclude_tab)
        
        file_group = QGroupBox("文件属性过滤")
        file_layout = QVBoxLayout(file_group)
        
        self.chk_exclude_hidden = QCheckBox("排除隐藏文件/文件夹")
        self.chk_exclude_system = QCheckBox("排除系统文件/文件夹")
        
        file_layout.addWidget(self.chk_exclude_hidden)
        file_layout.addWidget(self.chk_exclude_system)
        
        path_group = QGroupBox("排除路径 (每行一个)")
        path_layout = QVBoxLayout(path_group)
        
        self.txt_exclude_paths = QTextEdit()
        self.txt_exclude_paths.setPlaceholderText("例如:\nC:\\Windows\nC:\\Program Files")
        
        path_layout.addWidget(self.txt_exclude_paths)
        
        ext_group = QGroupBox("排除后缀名 (每行一个)")
        ext_layout = QVBoxLayout(ext_group)
        
        self.txt_exclude_exts = QTextEdit()
        self.txt_exclude_exts.setPlaceholderText("例如:\n.tmp\n.temp\n.log")
        
        ext_layout.addWidget(self.txt_exclude_exts)
        
        layout.addWidget(file_group)
        layout.addWidget(path_group)
        layout.addWidget(ext_group)

    def _refresh_drive_list(self):
        self.drive_list.clear()
        drives = self.indexer.get_available_drives()
        exclude_drives = self.config.get("index.exclude_drives", [])
        
        for drive in drives:
            item = QListWidgetItem(drive)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            if drive in exclude_drives:
                item.setCheckState(Qt.Unchecked)
            else:
                item.setCheckState(Qt.Checked)
            self.drive_list.addItem(item)

    def _load_settings(self):
        self.chk_auto_start.setChecked(self.config.get("general.auto_start", False))
        self.chk_minimize_tray.setChecked(self.config.get("general.minimize_to_tray", True))
        self.chk_show_notifications.setChecked(self.config.get("general.show_notifications", True))
        self.chk_always_on_top.setChecked(self.config.get("window.always_on_top", False))
        
        self.chk_auto_index.setChecked(self.config.get("index.auto_index_on_startup", True))
        self.chk_incremental.setChecked(self.config.get("index.incremental_update", True))
        self.spin_interval.setValue(self.config.get("index.update_interval_minutes", 30))
        
        search_type = self.config.get("search.default_search_type", "fuzzy")
        index = self.cmb_search_type.findData(search_type)
        if index >= 0:
            self.cmb_search_type.setCurrentIndex(index)
        
        self.chk_match_case.setChecked(self.config.get("search.match_case", False))
        self.chk_match_whole_word.setChecked(self.config.get("search.match_whole_word", False))
        self.chk_match_path.setChecked(self.config.get("search.match_path", False))
        self.spin_result_limit.setValue(self.config.get("ui.result_limit", 10000))
        
        self.chk_exclude_hidden.setChecked(self.config.get("index.exclude_hidden", True))
        self.chk_exclude_system.setChecked(self.config.get("index.exclude_system", True))
        
        exclude_paths = self.config.get("index.exclude_paths", [])
        self.txt_exclude_paths.setPlainText("\n".join(exclude_paths))
        
        exclude_exts = self.config.get("index.exclude_extensions", [])
        self.txt_exclude_exts.setPlainText("\n".join(exclude_exts))

    def _save_settings(self):
        self.config.set("general.auto_start", self.chk_auto_start.isChecked())
        self.config.set("general.minimize_to_tray", self.chk_minimize_tray.isChecked())
        self.config.set("general.show_notifications", self.chk_show_notifications.isChecked())
        self.config.set("window.always_on_top", self.chk_always_on_top.isChecked())
        
        self.config.set("index.auto_index_on_startup", self.chk_auto_index.isChecked())
        self.config.set("index.incremental_update", self.chk_incremental.isChecked())
        self.config.set("index.update_interval_minutes", self.spin_interval.value())
        
        self.config.set("search.default_search_type", self.cmb_search_type.currentData())
        self.config.set("search.match_case", self.chk_match_case.isChecked())
        self.config.set("search.match_whole_word", self.chk_match_whole_word.isChecked())
        self.config.set("search.match_path", self.chk_match_path.isChecked())
        self.config.set("ui.result_limit", self.spin_result_limit.value())
        
        self.config.set("index.exclude_hidden", self.chk_exclude_hidden.isChecked())
        self.config.set("index.exclude_system", self.chk_exclude_system.isChecked())
        
        paths = [p.strip() for p in self.txt_exclude_paths.toPlainText().split("\n") if p.strip()]
        self.config.set("index.exclude_paths", paths)
        
        exts = [e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower() 
                for e in self.txt_exclude_exts.toPlainText().split("\n") if e.strip()]
        self.config.set("index.exclude_extensions", exts)
        
        exclude_drives = []
        for i in range(self.drive_list.count()):
            item = self.drive_list.item(i)
            if item.checkState() == Qt.Unchecked:
                exclude_drives.append(item.text())
        self.config.set("index.exclude_drives", exclude_drives)
        
        self.config.save_config()

    def _clear_history(self):
        reply = QMessageBox.question(
            self, "确认", "确定要清空所有搜索历史吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.config.clear_history()
            QMessageBox.information(self, "完成", "搜索历史已清空")

    def _clear_index(self):
        reply = QMessageBox.question(
            self, "确认", "确定要清空索引缓存吗？这需要重新构建索引。",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.config.clear_index()
            QMessageBox.information(self, "完成", "索引缓存已清空，请重新构建索引")

    def _reset_settings(self):
        reply = QMessageBox.question(
            self, "确认", "确定要恢复所有默认设置吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.config.reset_config()
            self._load_settings()
            QMessageBox.information(self, "完成", "设置已恢复为默认值")

    def _on_ok(self):
        self._save_settings()
        self.accept()

    def _on_apply(self):
        self._save_settings()
        QMessageBox.information(self, "完成", "设置已保存")

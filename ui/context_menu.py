import os
import sys
import subprocess
from typing import List, Optional
from PySide6.QtWidgets import QMenu, QApplication, QMessageBox
from PySide6.QtGui import QKeySequence, QAction
from PySide6.QtCore import QMimeData, Qt, Signal

from core.indexer import FileEntry


class ContextMenu(QMenu):
    open_requested = Signal(str)
    open_path_requested = Signal(str)
    copy_path_requested = Signal(str)
    rename_requested = Signal(str)
    delete_requested = Signal(str)
    properties_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._selected_entries: List[FileEntry] = []
        self._create_actions()

    def _create_actions(self):
        self.action_open = QAction("打开", self)
        self.action_open.setShortcut(QKeySequence("Enter"))
        self.action_open.triggered.connect(self._on_open)
        self.addAction(self.action_open)

        self.action_open_path = QAction("打开所在目录", self)
        self.action_open_path.setShortcut(QKeySequence("Ctrl+E"))
        self.action_open_path.triggered.connect(self._on_open_path)
        self.addAction(self.action_open_path)

        self.addSeparator()

        self.action_copy_path = QAction("复制完整路径", self)
        self.action_copy_path.setShortcut(QKeySequence("Ctrl+C"))
        self.action_copy_path.triggered.connect(self._on_copy_path)
        self.addAction(self.action_copy_path)

        self.action_copy_name = QAction("复制文件名", self)
        self.action_copy_name.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self.action_copy_name.triggered.connect(self._on_copy_name)
        self.addAction(self.action_copy_name)

        self.addSeparator()

        self.action_rename = QAction("重命名", self)
        self.action_rename.setShortcut(QKeySequence("F2"))
        self.action_rename.triggered.connect(self._on_rename)
        self.addAction(self.action_rename)

        self.action_delete = QAction("删除", self)
        self.action_delete.setShortcut(QKeySequence("Delete"))
        self.action_delete.triggered.connect(self._on_delete)
        self.addAction(self.action_delete)

        self.addSeparator()

        self.action_properties = QAction("属性", self)
        self.action_properties.setShortcut(QKeySequence("Alt+Enter"))
        self.action_properties.triggered.connect(self._on_properties)
        self.addAction(self.action_properties)

    def set_selected_entries(self, entries: List[FileEntry]):
        self._selected_entries = entries
        has_selection = len(entries) > 0
        is_single = len(entries) == 1

        self.action_open.setEnabled(is_single)
        self.action_open_path.setEnabled(is_single)
        self.action_copy_path.setEnabled(has_selection)
        self.action_copy_name.setEnabled(is_single)
        self.action_rename.setEnabled(is_single)
        self.action_delete.setEnabled(has_selection)
        self.action_properties.setEnabled(is_single)

    def _on_open(self):
        if len(self._selected_entries) == 1:
            entry = self._selected_entries[0]
            self.open_requested.emit(entry.path)

    def _on_open_path(self):
        if len(self._selected_entries) == 1:
            entry = self._selected_entries[0]
            folder_path = os.path.dirname(entry.path)
            self.open_path_requested.emit(folder_path)
            self._open_path_in_explorer(entry.path)

    def _on_copy_path(self):
        if self._selected_entries:
            paths = "\n".join([e.path for e in self._selected_entries])
            clipboard = QApplication.clipboard()
            clipboard.setText(paths)
            if len(self._selected_entries) == 1:
                self.copy_path_requested.emit(self._selected_entries[0].path)

    def _on_copy_name(self):
        if len(self._selected_entries) == 1:
            clipboard = QApplication.clipboard()
            clipboard.setText(self._selected_entries[0].name)

    def _on_rename(self):
        if len(self._selected_entries) == 1:
            entry = self._selected_entries[0]
            self.rename_requested.emit(entry.path)

    def _on_delete(self):
        if self._selected_entries:
            paths = [e.path for e in self._selected_entries]
            for path in paths:
                self.delete_requested.emit(path)

    def _on_properties(self):
        if len(self._selected_entries) == 1:
            entry = self._selected_entries[0]
            self.properties_requested.emit(entry.path)
            self._show_properties(entry)

    @staticmethod
    def open_file(path: str):
        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.run(["open", path])
            else:
                subprocess.run(["xdg-open", path])
            return True
        except Exception as e:
            QMessageBox.warning(None, "打开失败", f"无法打开文件:\n{str(e)}")
            return False

    @staticmethod
    def open_folder(path: str):
        try:
            if os.path.isdir(path):
                folder = path
            else:
                folder = os.path.dirname(path)
            
            if sys.platform == "win32":
                if os.path.isdir(path):
                    os.startfile(folder)
                else:
                    subprocess.run(["explorer", "/select,", path])
            elif sys.platform == "darwin":
                if os.path.isdir(path):
                    subprocess.run(["open", folder])
                else:
                    subprocess.run(["open", "-R", path])
            else:
                subprocess.run(["xdg-open", folder])
            return True
        except Exception as e:
            QMessageBox.warning(None, "打开失败", f"无法打开目录:\n{str(e)}")
            return False

    @staticmethod
    def _open_path_in_explorer(path: str):
        try:
            if sys.platform == "win32":
                subprocess.run(["explorer", "/select,", path])
            elif sys.platform == "darwin":
                subprocess.run(["open", "-R", path])
            else:
                folder = os.path.dirname(path)
                subprocess.run(["xdg-open", folder])
        except Exception as e:
            QMessageBox.warning(None, "打开失败", f"无法打开目录:\n{str(e)}")

    @staticmethod
    def _show_properties(entry: FileEntry):
        try:
            if sys.platform == "win32":
                import ctypes
                SW_SHOW = 5
                SEE_MASK_INVOKEIDLIST = 0x0C
                ctypes.windll.shell32.ShellExecuteW(
                    None, "properties", entry.path, None, None, SW_SHOW
                )
            else:
                info = f"文件名: {entry.name}\n"
                info += f"路径: {entry.path}\n"
                info += f"类型: {'文件夹' if entry.is_dir else '文件'}\n"
                if not entry.is_dir:
                    info += f"大小: {ContextMenu.format_size(entry.size)}\n"
                import datetime
                mtime = datetime.datetime.fromtimestamp(entry.modified_time)
                info += f"修改时间: {mtime.strftime('%Y-%m-%d %H:%M:%S')}\n"
                if entry.extension:
                    info += f"后缀名: {entry.extension}\n"
                QMessageBox.information(None, "属性", info)
        except Exception as e:
            QMessageBox.warning(None, "错误", f"无法显示属性:\n{str(e)}")

    @staticmethod
    def format_size(size: int) -> str:
        if size < 1024:
            return f"{size} B"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        elif size < 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        else:
            return f"{size / (1024 * 1024 * 1024):.2f} GB"

    @staticmethod
    def create_mime_data(entries: List[FileEntry]) -> QMimeData:
        mime_data = QMimeData()
        from PySide6.QtCore import QUrl
        urls = []
        for entry in entries:
            urls.append(QUrl.fromLocalFile(entry.path))
        mime_data.setUrls(urls)
        
        paths = "\n".join([e.path for e in entries])
        mime_data.setText(paths)
        
        return mime_data

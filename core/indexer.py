import os
import string
import threading
import time
import ctypes
from typing import Dict, List, Set, Optional, Callable, Tuple
from dataclasses import dataclass, field
from enum import Enum
import sys

from config.config_manager import ConfigManager


class IndexStatus(Enum):
    IDLE = "idle"
    SCANNING = "scanning"
    BUILDING = "building"
    SAVING = "saving"
    PAUSED = "paused"
    ERROR = "error"


@dataclass
class FileEntry:
    name: str
    path: str
    size: int
    modified_time: float
    is_dir: bool
    extension: str
    drive: str
    
    def to_dict(self) -> Dict:
        return {
            "n": self.name,
            "p": self.path,
            "s": self.size,
            "m": self.modified_time,
            "d": self.is_dir,
            "e": self.extension,
            "dr": self.drive
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'FileEntry':
        return cls(
            name=data.get("n", ""),
            path=data.get("p", ""),
            size=data.get("s", 0),
            modified_time=data.get("m", 0),
            is_dir=data.get("d", False),
            extension=data.get("e", ""),
            drive=data.get("dr", "")
        )


@dataclass
class IndexProgress:
    status: IndexStatus = IndexStatus.IDLE
    total_files: int = 0
    indexed_files: int = 0
    current_drive: str = ""
    current_path: str = ""
    error_message: str = ""
    drive_statuses: Dict[str, str] = field(default_factory=dict)
    
    def percentage(self) -> int:
        if self.total_files == 0:
            return 0
        return int((self.indexed_files / self.total_files) * 100)


class FileIndexer:
    def __init__(self):
        self.config = ConfigManager()
        self._index: List[FileEntry] = []
        self._index_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._index_thread: Optional[threading.Thread] = None
        self._progress = IndexProgress()
        self._progress_callbacks: List[Callable[[IndexProgress], None]] = []
        self._drive_cache: Dict[str, float] = {}
        
        self._FILE_ATTRIBUTE_HIDDEN = 0x02
        self._FILE_ATTRIBUTE_SYSTEM = 0x04
        self._FILE_ATTRIBUTE_DIRECTORY = 0x10

    def add_progress_callback(self, callback: Callable[[IndexProgress], None]) -> None:
        if callback not in self._progress_callbacks:
            self._progress_callbacks.append(callback)

    def remove_progress_callback(self, callback: Callable[[IndexProgress], None]) -> None:
        if callback in self._progress_callbacks:
            self._progress_callbacks.remove(callback)

    def _notify_progress(self) -> None:
        for callback in self._progress_callbacks:
            try:
                callback(self._progress)
            except Exception as e:
                print(f"进度回调错误: {e}")

    def _update_progress(self, **kwargs) -> None:
        for key, value in kwargs.items():
            if hasattr(self._progress, key):
                setattr(self._progress, key, value)
        self._notify_progress()

    def get_available_drives(self) -> List[str]:
        drives = []
        if sys.platform == "win32":
            try:
                bitmask = ctypes.windll.kernel32.GetLogicalDrives()
                for letter in string.ascii_uppercase:
                    if bitmask & 1:
                        drive = f"{letter}:\\"
                        if self._is_drive_ready(drive):
                            drives.append(drive)
                    bitmask >>= 1
            except Exception as e:
                print(f"获取盘符失败: {e}")
                for letter in string.ascii_uppercase:
                    drive = f"{letter}:\\"
                    if os.path.exists(drive) and self._is_drive_ready(drive):
                        drives.append(drive)
        else:
            drives.append("/")
        return drives

    def _is_drive_ready(self, drive: str) -> bool:
        try:
            return os.path.exists(drive)
        except:
            return False

    def _get_drive_type(self, drive: str) -> str:
        if sys.platform == "win32":
            try:
                DRIVE_REMOVABLE = 2
                DRIVE_FIXED = 3
                DRIVE_REMOTE = 4
                DRIVE_CDROM = 5
                DRIVE_RAMDISK = 6
                dtype = ctypes.windll.kernel32.GetDriveTypeW(drive)
                types = {
                    DRIVE_REMOVABLE: "removable",
                    DRIVE_FIXED: "fixed",
                    DRIVE_REMOTE: "remote",
                    DRIVE_CDROM: "cdrom",
                    DRIVE_RAMDISK: "ramdisk"
                }
                return types.get(dtype, "unknown")
            except:
                return "unknown"
        return "fixed"

    def _should_exclude_path(self, path: str, is_dir: bool, attributes: int) -> bool:
        exclude_paths = self.config.get("index.exclude_paths", [])
        exclude_drives = self.config.get("index.exclude_drives", [])
        exclude_hidden = self.config.get("index.exclude_hidden", True)
        exclude_system = self.config.get("index.exclude_system", True)
        
        drive = os.path.splitdrive(path)[0] + "\\"
        if drive in exclude_drives:
            return True
        
        for excl_path in exclude_paths:
            if path.lower().startswith(excl_path.lower()):
                return True
        
        if exclude_hidden and (attributes & self._FILE_ATTRIBUTE_HIDDEN):
            return True
        
        if exclude_system and (attributes & self._FILE_ATTRIBUTE_SYSTEM):
            return True
        
        return False

    def _should_exclude_file(self, name: str, extension: str) -> bool:
        exclude_exts = self.config.get("index.exclude_extensions", [])
        if extension.lower() in [ext.lower() for ext in exclude_exts]:
            return True
        
        name_lower = name.lower()
        if name_lower.startswith("~$") or name_lower.endswith(".tmp"):
            return True
        
        return False

    def _get_file_attributes(self, path: str) -> int:
        try:
            if sys.platform == "win32":
                return ctypes.windll.kernel32.GetFileAttributesW(path)
            return 0
        except:
            return 0

    def _scan_directory(self, root_path: str, drive: str, entries: List[FileEntry]) -> int:
        count = 0
        try:
            with os.scandir(root_path) as it:
                for entry in it:
                    if self._stop_event.is_set():
                        return count
                    
                    self._pause_event.wait()
                    
                    try:
                        attrs = self._get_file_attributes(entry.path)
                        is_dir = entry.is_dir(follow_symlinks=False)
                        
                        if self._should_exclude_path(entry.path, is_dir, attrs):
                            continue
                        
                        if not is_dir:
                            _, ext = os.path.splitext(entry.name)
                            if self._should_exclude_file(entry.name, ext):
                                continue
                        
                        try:
                            stat = entry.stat(follow_symlinks=False)
                        except:
                            continue
                        
                        file_entry = FileEntry(
                            name=entry.name,
                            path=entry.path,
                            size=stat.st_size if not is_dir else 0,
                            modified_time=stat.st_mtime,
                            is_dir=is_dir,
                            extension=os.path.splitext(entry.name)[1].lower(),
                            drive=drive
                        )
                        entries.append(file_entry)
                        count += 1
                        
                        if count % 1000 == 0:
                            self._update_progress(
                                indexed_files=len(self._index) + len(entries),
                                current_path=entry.path
                            )
                        
                        if is_dir:
                            count += self._scan_directory(entry.path, drive, entries)
                            
                    except PermissionError:
                        continue
                    except OSError:
                        continue
                    except Exception as e:
                        continue
                        
        except PermissionError:
            pass
        except OSError:
            pass
        except Exception as e:
            pass
            
        return count

    def _estimate_file_count(self, drives: List[str]) -> int:
        estimate = 0
        for drive in drives:
            try:
                if sys.platform == "win32":
                    free_bytes = ctypes.c_ulonglong(0)
                    total_bytes = ctypes.c_ulonglong(0)
                    ctypes.windll.kernel32.GetDiskFreeSpaceExW(
                        ctypes.c_wchar_p(drive),
                        ctypes.byref(free_bytes),
                        ctypes.byref(total_bytes),
                        None
                    )
                    estimate += int(total_bytes.value / 50000)
            except:
                estimate += 50000
        return max(estimate, 10000)

    def _build_index_worker(self, rebuild: bool = False) -> None:
        try:
            self._stop_event.clear()
            self._pause_event.set()
            
            if rebuild:
                with self._index_lock:
                    self._index.clear()
                self._drive_cache.clear()
                self.config.clear_index()
            
            else:
                saved_index = self.config.load_index()
                if saved_index:
                    with self._index_lock:
                        self._index = [FileEntry.from_dict(d) for d in saved_index.get("files", [])]
                        self._drive_cache = saved_index.get("drive_cache", {})
                    self._update_progress(
                        indexed_files=len(self._index),
                        status=IndexStatus.SCANNING
                    )
            
            drives = self.get_available_drives()
            drives = [d for d in drives if d not in self.config.get("index.exclude_drives", [])]
            
            if not drives:
                self._update_progress(
                    status=IndexStatus.ERROR,
                    error_message="未找到可用磁盘"
                )
                return
            
            estimated_total = self._estimate_file_count(drives)
            self._update_progress(
                status=IndexStatus.SCANNING,
                total_files=estimated_total
            )
            
            new_entries: List[FileEntry] = []
            
            for drive in drives:
                if self._stop_event.is_set():
                    break
                
                drive_type = self._get_drive_type(drive)
                if drive_type not in ["fixed", "removable"]:
                    continue
                
                self._update_progress(
                    current_drive=drive,
                    drive_statuses={drive: "扫描中"}
                )
                
                try:
                    entries_count = self._scan_directory(drive, drive, new_entries)
                    self._drive_cache[drive] = time.time()
                    self._update_progress(
                        drive_statuses={drive: f"完成 ({entries_count} 项)"}
                    )
                except Exception as e:
                    self._update_progress(
                        drive_statuses={drive: f"错误: {str(e)[:30]}"}
                    )
                    continue
            
            if not self._stop_event.is_set():
                self._update_progress(status=IndexStatus.BUILDING)
                
                if rebuild:
                    with self._index_lock:
                        self._index = new_entries
                else:
                    with self._index_lock:
                        existing_paths = {e.path for e in self._index}
                        for entry in new_entries:
                            if entry.path not in existing_paths:
                                self._index.append(entry)
                
                self._update_progress(
                    status=IndexStatus.SAVING,
                    indexed_files=len(self._index),
                    total_files=len(self._index)
                )
                
                index_data = {
                    "version": 1,
                    "created_at": time.time(),
                    "drive_cache": self._drive_cache,
                    "files": [e.to_dict() for e in self._index]
                }
                self.config.save_index(index_data)
                
                self._update_progress(status=IndexStatus.IDLE)
            
        except Exception as e:
            self._update_progress(
                status=IndexStatus.ERROR,
                error_message=str(e)
            )
        finally:
            self._stop_event.clear()
            self._pause_event.set()

    def start_index(self, rebuild: bool = False) -> bool:
        if self._index_thread and self._index_thread.is_alive():
            return False
        
        self._stop_event.clear()
        self._pause_event.set()
        self._index_thread = threading.Thread(
            target=self._build_index_worker,
            args=(rebuild,),
            daemon=True
        )
        self._index_thread.start()
        return True

    def stop_index(self) -> None:
        self._stop_event.set()
        self._pause_event.set()
        if self._index_thread:
            self._index_thread.join(timeout=2)

    def pause_index(self) -> None:
        self._pause_event.clear()
        self._update_progress(status=IndexStatus.PAUSED)

    def resume_index(self) -> None:
        self._pause_event.set()
        self._update_progress(status=IndexStatus.SCANNING)

    def is_running(self) -> bool:
        return self._index_thread is not None and self._index_thread.is_alive()

    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    def get_index(self) -> List[FileEntry]:
        with self._index_lock:
            return self._index.copy()

    def get_index_count(self) -> int:
        with self._index_lock:
            return len(self._index)

    def get_progress(self) -> IndexProgress:
        return self._progress

    def load_saved_index(self) -> bool:
        saved_index = self.config.load_index()
        if saved_index:
            try:
                with self._index_lock:
                    self._index = [FileEntry.from_dict(d) for d in saved_index.get("files", [])]
                    self._drive_cache = saved_index.get("drive_cache", {})
                self._update_progress(
                    indexed_files=len(self._index),
                    total_files=len(self._index)
                )
                return True
            except Exception as e:
                print(f"加载保存的索引失败: {e}")
        return False

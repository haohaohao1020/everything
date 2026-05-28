import re
import threading
import time
import fnmatch
from typing import List, Set, Optional, Callable, Tuple, Dict
from enum import Enum
from dataclasses import dataclass, field

from core.indexer import FileEntry, FileIndexer
from config.config_manager import ConfigManager


class SearchType(Enum):
    FUZZY = "fuzzy"
    PREFIX = "prefix"
    SUFFIX = "suffix"
    EXACT = "exact"
    WILDCARD = "wildcard"
    REGEX = "regex"


class FileCategory(Enum):
    ALL = "all"
    DOCUMENT = "document"
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"
    PROGRAM = "program"
    ARCHIVE = "archive"
    FOLDER = "folder"


CATEGORY_EXTENSIONS: Dict[FileCategory, Set[str]] = {
    FileCategory.DOCUMENT: {".doc", ".docx", ".pdf", ".txt", ".md", ".rtf", ".odt", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".pages", ".numbers", ".key"},
    FileCategory.IMAGE: {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico", ".tiff", ".raw", ".heic", ".psd", ".ai"},
    FileCategory.VIDEO: {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg", ".mpeg", ".3gp", ".rmvb", ".ts"},
    FileCategory.AUDIO: {".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a", ".ape", ".opus", ".mid", ".cda"},
    FileCategory.PROGRAM: {".exe", ".msi", ".bat", ".sh", ".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".swift", ".kt", ".apk"},
    FileCategory.ARCHIVE: {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".cab", ".z", ".tgz"}
}


@dataclass
class SearchResult:
    entries: List[FileEntry]
    total_count: int
    search_time: float
    keyword: str


@dataclass
class SearchOptions:
    search_type: SearchType = SearchType.FUZZY
    match_case: bool = False
    match_whole_word: bool = False
    match_path: bool = False
    category: FileCategory = FileCategory.ALL
    include_extensions: Set[str] = field(default_factory=set)
    exclude_extensions: Set[str] = field(default_factory=set)
    include_drives: Set[str] = field(default_factory=set)
    exclude_drives: Set[str] = field(default_factory=set)
    only_folders: bool = False
    only_files: bool = False
    min_size: Optional[int] = None
    max_size: Optional[int] = None
    date_from: Optional[float] = None
    date_to: Optional[float] = None
    result_limit: int = 10000


class SearchEngine:
    def __init__(self, indexer: FileIndexer):
        self.indexer = indexer
        self.config = ConfigManager()
        self._search_lock = threading.Lock()
        self._search_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._result_callbacks: List[Callable[[SearchResult], None]] = []
        self._last_keyword: str = ""
        self._last_options: Optional[SearchOptions] = None
        
        self._lowercase_index: List[Tuple[str, str, FileEntry]] = []
        self._index_build_lock = threading.Lock()

    def add_result_callback(self, callback: Callable[[SearchResult], None]) -> None:
        if callback not in self._result_callbacks:
            self._result_callbacks.append(callback)

    def remove_result_callback(self, callback: Callable[[SearchResult], None]) -> None:
        if callback in self._result_callbacks:
            self._result_callbacks.remove(callback)

    def _notify_result(self, result: SearchResult) -> None:
        for callback in self._result_callbacks:
            try:
                callback(result)
            except Exception as e:
                print(f"结果回调错误: {e}")

    def _build_lowercase_index(self) -> None:
        with self._index_build_lock:
            entries = self.indexer.get_index()
            self._lowercase_index = [
                (e.name.lower(), e.path.lower(), e) for e in entries
            ]

    def _compile_pattern(self, keyword: str, options: SearchOptions) -> Optional[re.Pattern]:
        try:
            if not options.match_case:
                keyword = keyword.lower()
            
            if options.search_type == SearchType.REGEX:
                flags = 0 if options.match_case else re.IGNORECASE
                return re.compile(keyword, flags)
            
            elif options.search_type == SearchType.WILDCARD:
                regex_pattern = fnmatch.translate(keyword)
                flags = 0 if options.match_case else re.IGNORECASE
                return re.compile(regex_pattern, flags)
            
            elif options.search_type == SearchType.EXACT:
                escaped = re.escape(keyword)
                pattern = f"^{escaped}$"
                flags = 0 if options.match_case else re.IGNORECASE
                return re.compile(pattern, flags)
            
            elif options.search_type == SearchType.PREFIX:
                escaped = re.escape(keyword)
                pattern = f"^{escaped}"
                flags = 0 if options.match_case else re.IGNORECASE
                return re.compile(pattern, flags)
            
            elif options.search_type == SearchType.SUFFIX:
                escaped = re.escape(keyword)
                pattern = f"{escaped}$"
                flags = 0 if options.match_case else re.IGNORECASE
                return re.compile(pattern, flags)
            
            elif options.search_type == SearchType.FUZZY:
                parts = re.split(r'\s+', keyword.strip())
                parts = [p for p in parts if p]
                if not parts:
                    return None
                escaped_parts = [re.escape(p) for p in parts]
                pattern = ".*".join(escaped_parts)
                flags = 0 if options.match_case else re.IGNORECASE
                return re.compile(pattern, flags)
            
        except re.error:
            return None
        
        return None

    def _match_filter(self, entry: FileEntry, options: SearchOptions) -> bool:
        if options.only_folders and not entry.is_dir:
            return False
        if options.only_files and entry.is_dir:
            return False
        
        if options.category == FileCategory.FOLDER:
            if not entry.is_dir:
                return False
        elif options.category != FileCategory.ALL:
            if entry.is_dir:
                return False
            exts = CATEGORY_EXTENSIONS.get(options.category, set())
            if exts and entry.extension not in exts:
                return False
        
        if options.include_extensions:
            if entry.extension not in options.include_extensions:
                return False
        
        if options.exclude_extensions:
            if entry.extension in options.exclude_extensions:
                return False
        
        if options.include_drives:
            if entry.drive not in options.include_drives:
                return False
        
        if options.exclude_drives:
            if entry.drive in options.exclude_drives:
                return False
        
        if options.min_size is not None and entry.size < options.min_size:
            return False
        
        if options.max_size is not None and entry.size > options.max_size:
            return False
        
        if options.date_from is not None and entry.modified_time < options.date_from:
            return False
        
        if options.date_to is not None and entry.modified_time > options.date_to:
            return False
        
        return True

    def _match_keyword(self, name_lower: str, path_lower: str, entry: FileEntry, 
                      keyword: str, pattern: Optional[re.Pattern], options: SearchOptions) -> bool:
        if pattern is None:
            return True
        
        if options.match_path:
            search_text = path_lower if not options.match_case else entry.path
        else:
            search_text = name_lower if not options.match_case else entry.name
        
        if options.search_type == SearchType.FUZZY and pattern is not None:
            return bool(pattern.search(search_text))
        
        if pattern:
            return bool(pattern.search(search_text))
        
        return False

    def _search_worker(self, keyword: str, options: SearchOptions) -> None:
        try:
            start_time = time.perf_counter()
            
            keyword = keyword.strip()
            
            if not self._lowercase_index or len(self._lowercase_index) != self.indexer.get_index_count():
                self._build_lowercase_index()
            
            pattern = self._compile_pattern(keyword, options) if keyword else None
            
            results: List[FileEntry] = []
            total_matched = 0
            
            search_keyword = keyword.lower() if not options.match_case else keyword
            
            with self._search_lock:
                for name_lower, path_lower, entry in self._lowercase_index:
                    if self._stop_event.is_set():
                        break
                    
                    if not self._match_filter(entry, options):
                        continue
                    
                    if keyword:
                        if not self._match_keyword(name_lower, path_lower, entry, search_keyword, pattern, options):
                            continue
                    
                    total_matched += 1
                    if len(results) < options.result_limit:
                        results.append(entry)
            
            search_time = time.perf_counter() - start_time
            
            if not self._stop_event.is_set():
                result = SearchResult(
                    entries=results,
                    total_count=total_matched,
                    search_time=search_time,
                    keyword=keyword
                )
                self._notify_result(result)
            
        except Exception as e:
            print(f"搜索错误: {e}")
            if not self._stop_event.is_set():
                result = SearchResult(
                    entries=[],
                    total_count=0,
                    search_time=0,
                    keyword=keyword
                )
                self._notify_result(result)

    def search(self, keyword: str, options: Optional[SearchOptions] = None, 
               async_search: bool = True) -> Optional[SearchResult]:
        if options is None:
            options = SearchOptions(
                match_case=self.config.get("search.match_case", False),
                match_whole_word=self.config.get("search.match_whole_word", False),
                match_path=self.config.get("search.match_path", False),
                result_limit=self.config.get("ui.result_limit", 10000)
            )
        
        self._stop_event.set()
        if self._search_thread and self._search_thread.is_alive():
            self._search_thread.join(timeout=0.1)
        
        self._stop_event.clear()
        self._last_keyword = keyword
        self._last_options = options
        
        if async_search:
            self._search_thread = threading.Thread(
                target=self._search_worker,
                args=(keyword, options),
                daemon=True
            )
            self._search_thread.start()
            return None
        else:
            self._search_worker(keyword, options)
            return SearchResult(entries=[], total_count=0, search_time=0, keyword=keyword)

    def search_sync(self, keyword: str, options: Optional[SearchOptions] = None) -> SearchResult:
        if options is None:
            options = SearchOptions(
                match_case=self.config.get("search.match_case", False),
                match_whole_word=self.config.get("search.match_whole_word", False),
                match_path=self.config.get("search.match_path", False),
                result_limit=self.config.get("ui.result_limit", 10000)
            )
        
        start_time = time.perf_counter()
        keyword = keyword.strip()
        
        if not self._lowercase_index or len(self._lowercase_index) != self.indexer.get_index_count():
            self._build_lowercase_index()
        
        pattern = self._compile_pattern(keyword, options) if keyword else None
        search_keyword = keyword.lower() if not options.match_case else keyword
        
        results: List[FileEntry] = []
        total_matched = 0
        
        for name_lower, path_lower, entry in self._lowercase_index:
            if not self._match_filter(entry, options):
                continue
            
            if keyword:
                if not self._match_keyword(name_lower, path_lower, entry, search_keyword, pattern, options):
                    continue
            
            total_matched += 1
            if len(results) < options.result_limit:
                results.append(entry)
        
        search_time = time.perf_counter() - start_time
        
        return SearchResult(
            entries=results,
            total_count=total_matched,
            search_time=search_time,
            keyword=keyword
        )

    def stop_search(self) -> None:
        self._stop_event.set()

    def is_searching(self) -> bool:
        return self._search_thread is not None and self._search_thread.is_alive()

    def get_suggestions(self, prefix: str, limit: int = 10) -> List[str]:
        if not prefix:
            return []
        
        prefix_lower = prefix.lower()
        suggestions: Set[str] = set()
        
        if not self._lowercase_index:
            self._build_lowercase_index()
        
        for name_lower, _, entry in self._lowercase_index:
            if name_lower.startswith(prefix_lower):
                suggestions.add(entry.name)
                if len(suggestions) >= limit * 2:
                    break
        
        return sorted(list(suggestions))[:limit]

    def refresh_index_cache(self) -> None:
        self._build_lowercase_index()

    @staticmethod
    def parse_search_query(query: str) -> Tuple[str, SearchOptions]:
        options = SearchOptions()
        keyword_parts: List[str] = []
        
        parts = query.split()
        for part in parts:
            if part.startswith("ext:"):
                ext = part[4:].lower()
                if not ext.startswith("."):
                    ext = "." + ext
                options.include_extensions.add(ext)
            elif part.startswith("!ext:"):
                ext = part[5:].lower()
                if not ext.startswith("."):
                    ext = "." + ext
                options.exclude_extensions.add(ext)
            elif part.startswith("size:>"):
                try:
                    options.min_size = int(part[6:])
                except ValueError:
                    keyword_parts.append(part)
            elif part.startswith("size:<"):
                try:
                    options.max_size = int(part[6:])
                except ValueError:
                    keyword_parts.append(part)
            elif part.lower() == "folder:" or part.lower() == "dir:":
                options.only_folders = True
            elif part.lower() == "file:":
                options.only_files = True
            elif part.lower() in ["doc:", "document:"]:
                options.category = FileCategory.DOCUMENT
            elif part.lower() in ["img:", "image:"]:
                options.category = FileCategory.IMAGE
            elif part.lower() in ["vid:", "video:"]:
                options.category = FileCategory.VIDEO
            elif part.lower() in ["audio:", "music:"]:
                options.category = FileCategory.AUDIO
            elif part.lower() in ["exe:", "program:"]:
                options.category = FileCategory.PROGRAM
            elif part.lower() in ["zip:", "archive:"]:
                options.category = FileCategory.ARCHIVE
            elif part.lower() == "path:":
                options.match_path = True
            elif part.lower() == "case:":
                options.match_case = True
            elif part.lower() == "exact:":
                options.search_type = SearchType.EXACT
            elif part.lower() == "prefix:":
                options.search_type = SearchType.PREFIX
            elif part.lower() == "suffix:":
                options.search_type = SearchType.SUFFIX
            elif part.lower() == "regex:":
                options.search_type = SearchType.REGEX
            elif "*" in part or "?" in part:
                options.search_type = SearchType.WILDCARD
                keyword_parts.append(part)
            else:
                lower_part = part.lower()
                is_extension = False
                
                if lower_part.startswith(".") and len(lower_part) > 1 and len(lower_part) <= 10:
                    if part[1:].isalnum():
                        options.include_extensions.add(lower_part)
                        is_extension = True
                
                if not is_extension and len(part) <= 8 and part.isalnum() and not any(c.isdigit() for c in part):
                    test_ext = "." + lower_part
                    common_extensions = {
                        ".txt", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
                        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico",
                        ".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v",
                        ".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a",
                        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso",
                        ".exe", ".msi", ".bat", ".sh", ".py", ".js", ".ts", ".java",
                        ".html", ".htm", ".css", ".json", ".xml", ".csv", ".md",
                        ".dll", ".sys", ".ini", ".cfg", ".conf", ".log", ".tmp"
                    }
                    if test_ext in common_extensions:
                        options.include_extensions.add(test_ext)
                        is_extension = True
                
                if not is_extension:
                    keyword_parts.append(part)
        
        keyword = " ".join(keyword_parts)
        return keyword, options

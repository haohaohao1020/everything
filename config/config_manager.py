import json
import os
import threading
from typing import Any, Dict, List, Optional


class ConfigManager:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self.config_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
        os.makedirs(self.config_dir, exist_ok=True)
        
        self.config_file = os.path.join(self.config_dir, "config.json")
        self.index_file = os.path.join(self.config_dir, "file_index.json")
        self.history_file = os.path.join(self.config_dir, "search_history.json")
        
        self._config_lock = threading.Lock()
        self._index_lock = threading.Lock()
        self._history_lock = threading.Lock()
        
        self._default_config = {
            "window": {
                "width": 1000,
                "height": 700,
                "x": 100,
                "y": 100,
                "always_on_top": False
            },
            "search": {
                "match_case": False,
                "match_whole_word": False,
                "match_path": False,
                "default_search_type": "fuzzy"
            },
            "index": {
                "auto_index_on_startup": True,
                "incremental_update": True,
                "update_interval_minutes": 30,
                "exclude_drives": [],
                "exclude_paths": [
                    "C:\\Windows",
                    "C:\\Program Files",
                    "C:\\Program Files (x86)",
                    "$Recycle.Bin",
                    "System Volume Information"
                ],
                "exclude_hidden": True,
                "exclude_system": True,
                "exclude_extensions": [".tmp", ".temp", ".log"]
            },
            "ui": {
                "theme": "light",
                "show_hidden_files": False,
                "show_system_files": False,
                "result_limit": 10000
            },
            "general": {
                "auto_start": False,
                "minimize_to_tray": True,
                "show_notifications": True
            },
            "filter": {
                "excluded_extensions": [],
                "included_extensions": []
            }
        }
        
        self.config = self._load_config()
        self.search_history = self._load_history()

    def _load_config(self) -> Dict[str, Any]:
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, "r", encoding="utf-8") as f:
                    config = json.load(f)
                    return self._merge_config(self._default_config, config)
        except Exception as e:
            print(f"加载配置失败: {e}")
        return self._default_config.copy()

    def _merge_config(self, default: Dict, user: Dict) -> Dict:
        merged = default.copy()
        for key, value in user.items():
            if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key] = self._merge_config(merged[key], value)
            else:
                merged[key] = value
        return merged

    def save_config(self) -> None:
        with self._config_lock:
            try:
                with open(self.config_file, "w", encoding="utf-8") as f:
                    json.dump(self.config, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"保存配置失败: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        keys = key.split(".")
        value = self.config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value

    def set(self, key: str, value: Any) -> None:
        keys = key.split(".")
        config = self.config
        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]
        config[keys[-1]] = value
        self.save_config()

    def _load_history(self) -> List[str]:
        try:
            if os.path.exists(self.history_file):
                with open(self.history_file, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            print(f"加载搜索历史失败: {e}")
        return []

    def save_history(self) -> None:
        with self._history_lock:
            try:
                with open(self.history_file, "w", encoding="utf-8") as f:
                    json.dump(self.search_history, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"保存搜索历史失败: {e}")

    def add_history(self, keyword: str) -> None:
        if not keyword or not keyword.strip():
            return
        keyword = keyword.strip()
        if keyword in self.search_history:
            self.search_history.remove(keyword)
        self.search_history.insert(0, keyword)
        if len(self.search_history) > 100:
            self.search_history = self.search_history[:100]
        self.save_history()

    def clear_history(self) -> None:
        self.search_history = []
        self.save_history()

    def save_index(self, index_data: Dict) -> None:
        with self._index_lock:
            try:
                temp_file = self.index_file + ".tmp"
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(index_data, f, ensure_ascii=False)
                if os.path.exists(self.index_file):
                    os.remove(self.index_file)
                os.rename(temp_file, self.index_file)
            except Exception as e:
                print(f"保存索引失败: {e}")
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except:
                        pass

    def load_index(self) -> Optional[Dict]:
        try:
            if os.path.exists(self.index_file):
                with open(self.index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            print(f"加载索引失败: {e}")
        return None

    def clear_index(self) -> None:
        try:
            if os.path.exists(self.index_file):
                os.remove(self.index_file)
        except Exception as e:
            print(f"清除索引失败: {e}")

    def get_data_dir(self) -> str:
        return self.config_dir

    def reset_config(self) -> None:
        self.config = self._default_config.copy()
        self.save_config()

import sys
import os
import traceback
from typing import Type
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon

def global_exception_handler(exc_type: Type[BaseException], exc_value: BaseException, exc_traceback):
    tb_str = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    
    error_msg = f"程序发生未处理的异常:\n\n{str(exc_value)}\n\n详细信息:\n{tb_str}"
    
    try:
        with open(os.path.join(os.path.dirname(__file__), "data", "error.log"), "a", encoding="utf-8") as f:
            f.write(f"\n{'='*60}\n")
            import datetime
            f.write(f"时间: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(tb_str)
            f.write(f"{'='*60}\n")
    except:
        pass
    
    try:
        QMessageBox.critical(None, "程序错误", error_msg)
    except:
        print(error_msg)
    
    sys.__excepthook__(exc_type, exc_value, exc_traceback)

def main():
    sys.excepthook = global_exception_handler
    
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    
    app = QApplication(sys.argv)
    app.setApplicationName("极速搜索")
    app.setApplicationDisplayName("极速搜索 - Everything")
    app.setOrganizationName("FastSearch")
    
    try:
        app.setWindowIcon(app.style().standardIcon(QApplication.style().SP_FileDialogListView))
    except:
        pass
    
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    
    from ui.main_window import MainWindow
    
    try:
        window = MainWindow()
        window.show()
    except Exception as e:
        QMessageBox.critical(None, "启动失败", f"程序启动失败:\n{str(e)}\n\n{traceback.format_exc()}")
        sys.exit(1)
    
    exit_code = app.exec()
    
    return exit_code

if __name__ == "__main__":
    sys.exit(main())

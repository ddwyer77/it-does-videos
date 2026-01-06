"""Main entry point for the Batch Video Builder application."""

import sys
from PySide6.QtWidgets import QApplication
from .ui.app_main_window import AppMainWindow


def main():
    """Run the application."""
    app = QApplication(sys.argv)
    
    # Set application metadata
    app.setApplicationName("Batch Video Builder")
    app.setOrganizationName("BatchVideoBuilder")
    
    # Create and show main window
    window = AppMainWindow()
    window.show()
    
    # Run event loop
    sys.exit(app.exec())


if __name__ == "__main__":
    main()


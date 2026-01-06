"""Main entry point for the Batch Video Builder application."""

import sys
from PySide6.QtWidgets import QApplication
from .ui import MainWindow


def main():
    """Run the application."""
    app = QApplication(sys.argv)
    
    # Set application metadata
    app.setApplicationName("Batch Video Builder")
    app.setOrganizationName("BatchVideoBuilder")
    
    # Create and show main window
    window = MainWindow()
    window.show()
    
    # Run event loop
    sys.exit(app.exec())


if __name__ == "__main__":
    main()


#!/usr/bin/env python3
"""Verify that the application is properly installed and ready to run."""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))


def check_python_version():
    """Check Python version."""
    version = sys.version_info
    if version.major == 3 and version.minor >= 11:
        print(f"✓ Python {version.major}.{version.minor}.{version.micro}")
        return True
    else:
        print(f"✗ Python {version.major}.{version.minor}.{version.micro} (need 3.11+)")
        return False


def check_dependencies():
    """Check if all required packages are installed."""
    required = {
        'PySide6': 'PySide6',
        'replicate': 'replicate',
        'PIL': 'Pillow',
        'pillow_heif': 'pillow-heif',
        'requests': 'requests',
    }
    
    missing = []
    
    for module, package in required.items():
        try:
            __import__(module)
            print(f"✓ {package}")
        except ImportError:
            print(f"✗ {package} (missing)")
            missing.append(package)
    
    return len(missing) == 0


def check_ffmpeg():
    """Check FFmpeg installation."""
    from app.core.ffmpeg_mux import check_ffmpeg_installed
    
    is_installed, message = check_ffmpeg_installed()
    if is_installed:
        print(f"✓ FFmpeg: {message.split()[0]}")  # Just show version part
        return True
    else:
        print(f"✗ FFmpeg: {message}")
        return False


def check_app_structure():
    """Check that app structure is correct."""
    project_root = Path(__file__).parent.parent
    
    required_paths = [
        'app/__init__.py',
        'app/__main__.py',
        'app/core/models.py',
        'app/core/replicate_client.py',
        'app/core/ffmpeg_mux.py',
        'app/core/file_utils.py',
        'app/core/scheduler.py',
        'app/core/cost.py',
        'app/core/logger.py',
        'app/ui/main_window.py',
        'app/ui/widgets.py',
        'requirements.txt',
        'README.md',
    ]
    
    all_exist = True
    for path_str in required_paths:
        path = project_root / path_str
        if path.exists():
            pass  # Don't print each one to keep output clean
        else:
            print(f"✗ Missing: {path_str}")
            all_exist = False
    
    if all_exist:
        print("✓ App structure complete")
    
    return all_exist


def check_imports():
    """Check that core modules can be imported."""
    try:
        from app.core import models, replicate_client, ffmpeg_mux, file_utils
        from app.core import scheduler, cost, logger
        from app.ui import main_window, widgets
        print("✓ All modules import successfully")
        return True
    except ImportError as e:
        print(f"✗ Import error: {e}")
        return False


def main():
    """Run all checks."""
    print("=" * 60)
    print("Batch Video Builder - Installation Verification")
    print("=" * 60)
    print()
    
    checks = [
        ("Python Version", check_python_version),
        ("Dependencies", check_dependencies),
        ("FFmpeg", check_ffmpeg),
        ("App Structure", check_app_structure),
        ("Module Imports", check_imports),
    ]
    
    results = []
    
    for name, check_func in checks:
        print(f"\n{name}:")
        print("-" * 40)
        try:
            result = check_func()
            results.append(result)
        except Exception as e:
            print(f"✗ Check failed with error: {e}")
            results.append(False)
    
    print()
    print("=" * 60)
    
    if all(results):
        print("✓ All checks passed! Ready to run the application.")
        print()
        print("To start the app:")
        print("  python -m app")
        print()
        print("Or use the dev script:")
        print("  ./scripts/dev_run.sh")
        return 0
    else:
        print("✗ Some checks failed. Please fix the issues above.")
        print()
        print("To install dependencies:")
        print("  pip install -r requirements.txt")
        print()
        print("To install FFmpeg:")
        print("  brew install ffmpeg")
        return 1


if __name__ == "__main__":
    sys.exit(main())


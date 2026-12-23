"""Tests use their own throwaway database and files, never the real ones."""
import os
import tempfile

_dir = tempfile.mkdtemp(prefix="queuevision-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_dir, 'test.db')}"
os.environ["CAMERA_KEY"] = "test-camera-key"
os.environ["ZONES_PATH"] = os.path.join(_dir, "zones.json")
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin123"

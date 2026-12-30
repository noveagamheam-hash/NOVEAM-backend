"""Compatibility entry point with no initialization side effects on import."""
from firebase_config import initialize_firebase


if __name__ == "__main__":
    app = initialize_firebase()
    print("Firebase Admin initialized" if app else "Firebase Admin not configured")

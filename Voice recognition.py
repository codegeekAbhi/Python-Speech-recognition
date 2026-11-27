"""Original speech-to-text entry point."""
import sys
from speech import entry

if __name__ == "__main__":
    entry(["transcribe", *sys.argv[1:]])

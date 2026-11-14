"""Run management commands against the cloud database from a local terminal."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
load_dotenv(root / ".env.vercel", override=False)
os.environ["DJANGO_SETTINGS_MODULE"] = "config.vercel"

from django.core.management import execute_from_command_line

execute_from_command_line(sys.argv)

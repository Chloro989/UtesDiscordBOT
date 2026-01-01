import os
from os.path import join, dirname
from dotenv import load_dotenv

load_dotenv(verbose=True)

dotenv_path = join(dirname(__file__), ".env")
load_dotenv(dotenv_path)

botToken = os.environ.get("Bot_Token")
channelID = os.environ.get("Channel_ID")
SPREADSHEET_KEY = os.environ.get("SPREADSHEET_KEY")
ROLECOUNT_SHEET = os.environ.get("ROLECOUNT_SHEET")

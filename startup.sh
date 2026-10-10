#!/bin/bash
pip install -r requirements.txt
playwright install chromium
gunicorn --bind=0.0.0.0 --timeout 1200 app:app
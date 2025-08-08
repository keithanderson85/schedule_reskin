import sys
import os

# Add your project directory to the Python path
path = '/home/YOUR_PYTHONYWHERE_USERNAME/schedule_reskin'
if path not in sys.path:
    sys.path.append(path)

# Import your Flask app
from app import app as application

# PythonAnywhere looks for an 'application' object in this file 
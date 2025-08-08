# Reno Ice Hockey Schedule Viewer

A modern, user-friendly web application for viewing the Reno Ice hockey schedule.

## Features

- Clean, responsive design
- Easy-to-read game cards
- Filter by stat class, league, and season
- Direct links to game details
- Mobile-friendly interface

## Setup

1. Create a virtual environment (recommended):
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Run the application:
```bash
python app.py
```

4. Open your browser and navigate to `http://localhost:5000`

## Usage

- Use the dropdown menus at the top to filter games by stat class, league, and season
- Click on game cards to view more details
- The schedule automatically updates when you change filters

## Technologies Used

- Flask (Python web framework)
- Bootstrap 5 (CSS framework)
- Font Awesome (icons)
- BeautifulSoup4 (web scraping) 
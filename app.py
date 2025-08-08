from flask import Flask, render_template, jsonify, request
import requests
from bs4 import BeautifulSoup
from datetime import datetime
import logging
import re

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_URL = "https://stats.renoice.timetoscore.com"

def parse_game_details(html_content):
    soup = BeautifulSoup(html_content, 'html.parser')
    game_data = {
        'date': '',
        'time': '',
        'rink': '',
        'level': '',
        'away_team': '',
        'home_team': '',
        'away_score': '',
        'home_score': '',
        'away_periods': [],
        'home_periods': [],
        'away_goals': [],
        'home_goals': [],
        'away_penalties': [],
        'home_penalties': [],
        'away_players': [],
        'home_players': []
    }
    header_text = ""
    try:
        # Parse header information
        header_table = soup.find('table')
        if header_table:
            header_text = header_table.text
            logger.info(f"Header text: {header_text[:200]}...")  # Log first 200 chars
            
            # Extract date more robustly
            try:
                if 'Date:' in header_text:
                    game_data['date'] = header_text.split('Date:')[1].split('Time:')[0].strip()
                else:
                    logger.warning("Date: not found in header text")
                    game_data['date'] = ''
            except Exception as e:
                logger.error(f"Error extracting date: {e}")
                game_data['date'] = ''
            
            # Extract time more robustly  
            try:
                if 'Time:' in header_text:
                    game_data['time'] = header_text.split('Time:')[1].split('League:')[0].strip()
                else:
                    logger.warning("Time: not found in header text")
                    game_data['time'] = ''
            except Exception as e:
                logger.error(f"Error extracting time: {e}")
                game_data['time'] = ''
                
            # Extract rink/location more robustly
            try:
                if 'Location:' in header_text:
                    game_data['rink'] = header_text.split('Location:')[1].split('League:')[0].strip()
                elif 'Rink:' in header_text:
                    game_data['rink'] = header_text.split('Rink:')[1].split('League:')[0].strip()
                else:
                    logger.warning("Location/Rink not found in header text")
                    game_data['rink'] = ''
            except Exception as e:
                logger.error(f"Error extracting rink/location: {e}")
                game_data['rink'] = ''

            logger.info(f"Extracted date: '{game_data['date']}', time: '{game_data['time']}'")
            
            # Only show 'Senior X' for level
            try:
                if 'Level:' in header_text:
                    level = header_text.split('Level:')[1].split('Attendance:')[0].strip()
                    if level.startswith('Senior'):
                        game_data['level'] = level
                    else:
                        game_data['level'] = level.split()[0] if level else ''
                else:
                    logger.warning("Level: not found in header text")
                    game_data['level'] = ''
            except Exception as e:
                logger.error(f"Error extracting level: {e}")
                game_data['level'] = ''
        else:
            logger.warning("No header table found")
        
        # Try to extract team names from the first table directly
        if header_text and 'Visitor' in header_text and 'Home' in header_text:
            visitor_match = re.search(r'Visitor\s*([A-Za-z\s&]+)', header_text)
            if visitor_match:
                game_data['away_team'] = visitor_match.group(1).strip()
                logger.info(f"Extracted away team from header: {game_data['away_team']}")
                
            home_match = re.search(r'Home\s*([A-Za-z\s&]+)', header_text)
            if home_match:
                game_data['home_team'] = home_match.group(1).strip()
                logger.info(f"Extracted home team from header: {game_data['home_team']}")
        
        # Parse team names and scores from the 'Team Name' table (robust for th/td structure)
        team_name_table = None
        for t in soup.find_all('table'):
            if 'Team Name' in t.text and 'Visitor' in t.text and 'Home' in t.text:
                team_name_table = t
                break
        # Save cleaned team names from the score table for fallback
        score_away_team = ''
        score_home_team = ''
        if team_name_table:
            rows = team_name_table.find_all('tr')
            for row in rows:
                cells = row.find_all(['th', 'td'])
                logger.info(f"Team row: {[c.text for c in cells]}")
                if len(cells) >= 8:
                    label = cells[0].text.strip()
                    name = cells[1].text.strip()
                    # More robust clean up: remove any trailing numbers, spaces, and non-word characters
                    clean_name = re.sub(r'\s*\d+\s*$', '', name).strip()
                    clean_name = re.sub(r'[\W_]+$', '', clean_name).strip()
                    final_score = cells[6].text.strip()
                    logger.info(f"Raw team name: '{name}', Cleaned team name: '{clean_name}'")
                    if label == 'Visitor':
                        score_away_team = clean_name
                        game_data['away_team'] = clean_name  # Set the team name in game_data
                        game_data['away_score'] = final_score
                    elif label == 'Home':
                        score_home_team = clean_name
                        game_data['home_team'] = clean_name  # Set the team name in game_data
                        game_data['home_score'] = final_score
                    logger.info(f"Parsed team: {clean_name}, score: {final_score}")
        
        # Parse player tables by finding the main table and then the left/right aligned tables
        main_table = soup.find('table', {'width': '100%'})
        if not main_table:
            logger.warning("Could not find main table")
            return game_data

        # Find all tables with 'Players in Game' in their text
        player_tables = []
        for table in soup.find_all('table'):
            if 'Players in Game' in table.text or 'Players in game' in table.text:
                player_tables.append(table)

        logger.info(f"Found {len(player_tables)} player tables")
        
        # Prepare cleaned team names to compare when deciding away/home for player tables
        cleaned_away_name = clean_team_name(game_data['away_team']).lower() if game_data['away_team'] else ''
        cleaned_home_name = clean_team_name(game_data['home_team']).lower() if game_data['home_team'] else ''
        
        # Parse each player table
        for table in player_tables:
            # Get team name from header
            header = table.find('th')
            if not header:
                continue
                
            header_text = header.text.strip()
            if 'Players in Game' in header_text:
                team_name = header_text.split('Players in Game')[0].strip()
            else:
                team_name = header_text.split('Players in game')[0].strip()

            # Decide if this is away or home by comparing cleaned names
            team_name_cleaned = clean_team_name(team_name).lower()
            is_away = None
            if cleaned_away_name and team_name_cleaned and team_name_cleaned in cleaned_away_name:
                is_away = True
            elif cleaned_home_name and team_name_cleaned and team_name_cleaned in cleaned_home_name:
                is_away = False
            else:
                # Fallback: assign to the team with fewer players so far
                is_away = len(game_data['away_players']) <= len(game_data['home_players'])
                
            logger.info(f"Processing {'away' if is_away else 'home'} team: {team_name}")
            
            # If we don't already have team names from the score table, use these
            if is_away and not game_data['away_team']:
                game_data['away_team'] = team_name
                logger.info(f"Using team name from player table for away: {team_name}")
            elif not is_away and not game_data['home_team']:
                game_data['home_team'] = team_name
                logger.info(f"Using team name from player table for home: {team_name}")
            
            # Find the inner table with player data
            inner_table = table.find('table', {'width': '100%'})
            if not inner_table:
                continue
                
            # Get all rows after the header
            rows = inner_table.find_all('tr')[1:]  # Skip header row
            for row in rows:
                cols = [c.text.strip() for c in row.find_all('td')]
                if len(cols) >= 3:  # We need at least 3 columns for first set of player data
                    # First set of columns (left side)
                    number1, position1, name1 = cols[0:3]
                    # Skip invalid player data
                    if (number1 and name1 and 
                        '#' not in name1 and
                        'DOBSON' not in number1 and  # Filter out the problematic string
                        len(name1.split()) <= 3 and
                        len(name1) <= 30 and
                        name1 != '&nbsp;'):  # Skip non-breaking spaces
                        player1 = {'number': number1, 'name': name1, 'position': position1}
                        if is_away:
                            game_data['away_players'].append(player1)
                            logger.info(f"Added player to away: {player1}")
                        else:
                            game_data['home_players'].append(player1)
                            logger.info(f"Added player to home: {player1}")
                    else:
                        logger.info(f"Skipping invalid player data: {number1}, {name1}")
                    
                    # Second set of columns (right side) - only if we have enough columns
                    if len(cols) >= 6:
                        number2, position2, name2 = cols[3:6]
                        # Skip invalid player data or empty cells
                        if (number2 and name2 and 
                            '#' not in name2 and
                            'DOBSON' not in number2 and  # Filter out the problematic string
                            len(name2.split()) <= 3 and
                            len(name2) <= 30 and
                            name2 != '&nbsp;'):  # Skip non-breaking spaces
                            player2 = {'number': number2, 'name': name2, 'position': position2}
                            if is_away:
                                game_data['away_players'].append(player2)
                                logger.info(f"Added player to away: {player2}")
                            else:
                                game_data['home_players'].append(player2)
                                logger.info(f"Added player to home: {player2}")
                        else:
                            logger.info(f"Skipping invalid or empty player data: {number2}, {name2}")
                    else:
                        logger.info(f"Row has only {len(cols)} columns, skipping right side")

        # Remove duplicate players by number for each team
        def dedup_players(players):
            seen = set()
            deduped = []
            for p in players:
                # Skip obviously invalid entries containing specific patterns
                if ('#Name' in p['name'] or 
                    p['name'].count('#') > 0 or   # Contains hash symbols
                    'DOBSON' in p['number']):     # Contains the problematic long string
                    logger.info(f"Filtering out invalid player: {p}")
                    continue
                
                if p['number'] not in seen:
                    deduped.append(p)
                    seen.add(p['number'])
            return deduped

        game_data['away_players'] = dedup_players(game_data['away_players'])
        game_data['home_players'] = dedup_players(game_data['home_players'])
        
        # Sort rosters by player number
        def sort_roster(player):
            try:
                return int(player['number'])
            except ValueError:
                return float('inf')
        
        game_data['away_players'].sort(key=sort_roster)
        game_data['home_players'].sort(key=sort_roster)
        
        logger.info(f"Parsed players for away_players: {game_data['away_players']}")
        logger.info(f"Parsed players for home_players: {game_data['home_players']}")

        # Parse scoring by order: first 'Scoring' is away, second is home
        scoring_tables = [t for t in soup.find_all('table') if 'Scoring' in t.text]
        logger.info(f"Found {len(scoring_tables)} scoring tables")
        
        for idx, table in enumerate(scoring_tables):
            rows = table.find_all('tr')[2:]  # Skip header rows
            for row in rows:
                cols = [c.text.strip() for c in row.find_all('td')]
                if len(cols) >= 5:
                    period = cols[0]
                    time = cols[1]
                    goal_type = cols[2]  # Could be empty, SH, PP, etc.
                    goal_number = cols[3]
                    assists = []
                    if len(cols) > 4 and cols[4]:
                        assists = [a.strip() for a in cols[4].split(',') if a.strip()]
                    
                    if goal_number:  # Only add if there's a goal number
                        goal = {
                            'period': period,
                            'time': time,
                            'type': goal_type,
                            'number': goal_number,
                            'assists': assists
                        }
                        if idx == 0:  # First scoring table is away team
                            game_data['away_goals'].append(goal)
                            logger.info(f"Added goal to away: {goal}")
                        else:  # Second scoring table is home team
                            game_data['home_goals'].append(goal)
                            logger.info(f"Added goal to home: {goal}")

        # Calculate period scores
        for goal in game_data['away_goals']:
            period = int(goal['period'])
            while len(game_data['away_periods']) < period:
                game_data['away_periods'].append('0')
            game_data['away_periods'][period-1] = str(int(game_data['away_periods'][period-1]) + 1)
            
        for goal in game_data['home_goals']:
            period = int(goal['period'])
            while len(game_data['home_periods']) < period:
                game_data['home_periods'].append('0')
            game_data['home_periods'][period-1] = str(int(game_data['home_periods'][period-1]) + 1)

        # Calculate final scores from goals if not already set
        if not game_data['away_score'] or game_data['away_score'] == '':
            game_data['away_score'] = str(len(game_data['away_goals']))
            logger.info(f"Calculated away score from goals: {game_data['away_score']}")
            
        if not game_data['home_score'] or game_data['home_score'] == '':
            game_data['home_score'] = str(len(game_data['home_goals']))
            logger.info(f"Calculated home score from goals: {game_data['home_score']}")

        # Parse penalties by order: first 'Penalties' is away, second is home
        penalty_tables = [t for t in soup.find_all('table') if 'Penalties' in t.text]
        for idx, table in enumerate(penalty_tables):
            rows = table.find_all('tr')[1:]
            for row in rows:
                cols = row.find_all('td')
                if len(cols) >= 5:
                    period = cols[0].text.strip()
                    number = cols[1].text.strip()
                    infraction = cols[2].text.strip()
                    minutes = cols[3].text.strip()
                    time = cols[4].text.strip()
                    
                    # Skip invalid penalty entries (header information mixed in)
                    if ('League:' in period or 'League:' in time or 'League:' in number or
                        'League:' in infraction or 'League:' in minutes or
                        'Location:' in period or 'Location:' in time or 'Location:' in number or
                        'Location:' in infraction or 'Location:' in minutes or
                        'Attendance:' in period or 'Attendance:' in time or 'Attendance:' in number or
                        'Attendance:' in infraction or 'Attendance:' in minutes):
                        logger.info(f"Skipping invalid penalty entry: {period}, {time}, {number}, {infraction}, {minutes}")
                        continue
                        
                    # Also ensure period is a number
                    if not period.isdigit():
                        logger.info(f"Skipping penalty with non-numeric period: {period}")
                        continue
                    
                    penalty = {
                        'period': period,
                        'time': time,
                        'number': number,
                        'infraction': infraction,
                        'minutes': minutes
                    }
                    if idx == 0:
                        game_data['away_penalties'].append(penalty)
                    else:
                        game_data['home_penalties'].append(penalty)
        # Sort goals and penalties by period and time
        def sort_events(event):
            period = int(event['period'])
            time_parts = event['time'].split(':')
            minutes = int(time_parts[0])
            seconds = int(time_parts[1]) if len(time_parts) > 1 else 0
            return (period, -minutes, -seconds)
        game_data['away_goals'].sort(key=sort_events)
        game_data['home_goals'].sort(key=sort_events)
        game_data['away_penalties'].sort(key=sort_events)
        game_data['home_penalties'].sort(key=sort_events)
        
        # Final check to ensure we have team names
        if not game_data['away_team'] or not game_data['home_team']:
            # Try to extract from header comments
            comments_table = None
            for t in soup.find_all('table'):
                if 'Comments' in t.text:
                    comments_table = t
                    break
                    
            if comments_table:
                comments_text = comments_table.text
                # Look for team names in GM notes like "GM Battle Born CHRISTOPHER BRADBURY"
                gm_match = re.search(r'GM\s+([A-Za-z\s]+)\s+[A-Z\s]+', comments_text)
                if gm_match and not game_data['home_team']:
                    game_data['home_team'] = gm_match.group(1).strip()
                    logger.info(f"Extracted home team from GM note: {game_data['home_team']}")
                
                # Also try to extract from team name mentions in the header
                away_match = re.search(r'Visitor\s*([A-Za-z\s&]+)', comments_text)
                if away_match and not game_data['away_team']:
                    game_data['away_team'] = away_match.group(1).strip()
                    logger.info(f"Extracted away team from comments: {game_data['away_team']}")
                    
                home_match = re.search(r'Home\s*([A-Za-z\s&]+)', comments_text)
                if home_match and not game_data['home_team']:
                    game_data['home_team'] = home_match.group(1).strip()
                    logger.info(f"Extracted home team from comments: {game_data['home_team']}")
        
        # Post-process team names to remove any trailing numbers or codes
        if game_data['away_team']:
            game_data['away_team'] = clean_team_name(game_data['away_team'])
        if game_data['home_team']:
            game_data['home_team'] = clean_team_name(game_data['home_team'])
            
        logger.info(f"Final team names: away={game_data['away_team']}, home={game_data['home_team']}")

        # Add display_date with correct weekday
        try:
            logger.info(f"Parsing date: '{game_data['date']}'")
            # Parse the date in format "Wed Aug 20"
            if game_data['date']:
                date_parts = game_data['date'].split()
                if len(date_parts) == 3:
                    weekday, month, day = date_parts
                    # Convert month name to number
                    month_num = datetime.strptime(month, '%b').month
                    # Use current year since it's not in the date
                    year = datetime.now().year
                    date_obj = datetime(year, month_num, int(day))
                    game_data['display_date'] = f"{date_obj.strftime('%A')}, {date_obj.strftime('%B %d, %Y')}"
                    logger.info(f"Successfully parsed display_date: {game_data['display_date']}")
                else:
                    game_data['display_date'] = game_data['date']  # fallback to raw date
                    logger.info(f"Using raw date as fallback: {game_data['display_date']}")
            else:
                # If no date found, set a default
                game_data['display_date'] = "Date unavailable"
                logger.warning("No date found, using default")
        except Exception as e:
            logger.error(f"Error parsing date '{game_data['date']}': {e}")
            game_data['display_date'] = game_data['date'] if game_data['date'] else "Date unavailable"  # fallback
            logger.info(f"Using fallback display_date: {game_data['display_date']}")
    except Exception as e:
        logger.error(f"Error parsing game details: {e}")
        logger.error(f"HTML content: {html_content}")
    return game_data

def fetch_schedule(league='E', season=5):
    try:
        # First, let's get all games for the season
        url = f"{BASE_URL}/display-schedule.php?stat_class=1&league=1&season={season}"
        logger.info(f"Fetching schedule from: {url}")
        logger.info(f"Requested league: {league}, season: {season}")
        
        response = requests.get(url)
        response.raise_for_status()
        logger.info(f"Response status code: {response.status_code}")
        logger.info(f"Response content length: {len(response.text)}")
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        games = []
        table = soup.find('table')
        if not table:
            logger.warning("No table found in the response")
            return games
            
        rows = table.find_all('tr')[1:]  # Skip header row
        logger.info(f"Found {len(rows)} total rows in the table")
        
        # Log the first few rows to see the order from the source
        logger.info("First 5 rows from source table:")
        for i, row in enumerate(rows[:5]):
            cols = row.find_all('td')
            if len(cols) >= 10:
                date = cols[1].text.strip()
                time = cols[2].text.strip()
                level = cols[5].text.strip()
                away_team = clean_team_name(cols[6].text.strip())
                home_team = clean_team_name(cols[8].text.strip())
                logger.info(f"Row {i}: {date} {time} - {away_team} vs {home_team} (Level: {level})")
        
        def extract_score(text: str) -> str:
            """Normalize score cell text like '5 S' or 'F' to a simple value."""
            if not text:
                return ''
            stripped = text.strip()
            # Forfeit
            if stripped.upper().startswith('F'):
                return 'F'
            match = re.search(r"\d+", stripped)
            return match.group(0) if match else ''

        for row in rows:
            cols = row.find_all('td')
            if len(cols) >= 10:
                try:
                    link = cols[0].find('a')
                    date = cols[1].text.strip()
                    time = cols[2].text.strip()
                    rink = cols[3].text.strip()
                    level = cols[5].text.strip()
                    # Clean team names properly
                    away_team = clean_team_name(cols[6].text.strip())
                    home_team = clean_team_name(cols[8].text.strip())
                    away_score = extract_score(cols[7].text.strip())
                    home_score = extract_score(cols[9].text.strip())
                    
                    logger.info(f"Processing row - Level: {level}, Away: {away_team}, Home: {home_team}")
                    
                    # Assign game_id if there is a link
                    if link:
                        game_id = link['href'].split('game_id=')[1].split('&')[0]
                    else:
                        game_id = None

                    # Add display_date with correct weekday and a stable date key
                    try:
                        # Parse the date in format "Wed Aug 20"
                        date_parts = date.split()
                        if len(date_parts) == 3:
                            weekday, month, day = date_parts
                            # Convert month name to number
                            month_num = datetime.strptime(month, '%b').month
                            # Use current year since it's not in the date
                            year = datetime.now().year
                            date_obj = datetime(year, month_num, int(day))
                            display_date = f"{date_obj.strftime('%a')}, {date_obj.strftime('%B %d')}"
                            date_key = date_obj.strftime('%Y-%m-%d')
                        else:
                            display_date = date
                            # Fallback: attempt to build a key from raw string
                            date_key = date
                    except Exception as e:
                        logger.error(f"Error parsing date {date}: {e}")
                        display_date = date
                        date_key = date

                    # Compute a sortable timestamp combining date and time
                    try:
                        if 'M' in time:  # detect AM/PM
                            t_obj = datetime.strptime(time, '%I:%M %p')
                        else:
                            t_obj = datetime.strptime(time, '%H:%M')
                        sort_ts = datetime(date_obj.year, date_obj.month, date_obj.day, t_obj.hour, t_obj.minute).timestamp() if 'date_obj' in locals() else 0
                    except Exception:
                        sort_ts = 0

                    logger.info(f"Found game: {away_team} vs {home_team} - Level: {level}")
                    # If league is 'ALL', include all games, otherwise filter by league
                    if league == 'ALL' or level == f"Senior {league}":
                        game_data = {
                            'game_id': game_id,
                            'date': date,
                            'display_date': display_date,
                            'date_key': date_key,
                            'sort_ts': sort_ts,
                            'time': time,
                            'rink': rink,
                            'level': level,
                            'away_team': away_team,
                            'away_score': away_score,
                            'home_team': home_team,
                            'home_score': home_score
                        }
                        games.append(game_data)
                        logger.info(f"Added game: {game_data}")
                    else:
                        logger.info(f"Skipping game - Level {level} doesn't match requested league {league}")
                except Exception as e:
                    logger.error(f"Error parsing game row: {e}")
                    logger.error(f"Row content: {[col.text for col in cols]}")
                    continue
        
        logger.info(f"Returning {len(games)} games for league {league}")
        return games
        
    except requests.RequestException as e:
        logger.error(f"Error fetching schedule: {e}")
        return []
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        return []

def fetch_standings(league=1, season=5):
    print("FETCH_STANDINGS CALLED")
    url = f"{BASE_URL}/display-stats.php?league={league}"
    try:
        response = requests.get(url)
        response.raise_for_status()
        print("Fetched HTML length:", len(response.text))
        soup = BeautifulSoup(response.text, 'html.parser')

        standings = {}
        tables = soup.find_all('table')
        if not tables:
            return standings

        current_division = None
        for idx, row in enumerate(tables[0].find_all('tr')):
            cells = row.find_all(['td', 'th'])
            cell_texts = [cell.text.strip() for cell in cells]
            print(f"Row {idx}: {cell_texts}")
            # Detect division header
            if len(cells) == 1 and cells[0].text.strip().startswith('Senior '):
                current_division = cells[0].text.strip()
                if current_division.startswith('Senior Senior '):
                    current_division = current_division.replace('Senior Senior ', 'Senior ', 1)
                standings[current_division] = []
                print(f"  Found division: {current_division}")
            # Detect team row (10 columns, first is a digit, and we have a division)
            elif (
                current_division
                and len(cells) == 10
                and cells[0].text.strip().isdigit()
            ):
                team_data = {
                    'rank': cells[0].text.strip(),
                    'team': cells[1].text.strip(),
                    'gp': cells[2].text.strip(),
                    'w': cells[3].text.strip(),
                    'l': cells[4].text.strip(),
                    'sow': cells[5].text.strip(),
                    'sol': cells[6].text.strip(),
                    'pts': cells[7].text.strip(),
                    'pims': cells[8].text.strip(),
                    'streak': cells[9].text.strip(),
                }
                standings[current_division].append(team_data)
        print("STANDINGS RESULT:", standings)
        return standings
    except Exception as e:
        print(f"Error fetching standings: {str(e)}")
        return {}

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/schedule/<league>/<int:season>')
def get_schedule(league, season):
    try:
        games = fetch_schedule(league, season)
        return jsonify(games)
    except Exception as e:
        logger.error(f"Error in get_schedule: {e}")
        return jsonify([]), 500

@app.route('/game/<game_id>')
def game_details(game_id):
    try:
        url = f"{BASE_URL}/oss-scoresheet?game_id={game_id}&mode=display"
        response = requests.get(url)
        response.raise_for_status()
        
        game_data = parse_game_details(response.text)
        
        # Additional cleaning before rendering to ensure numbers are removed
        game_data['away_team'] = clean_team_name(game_data['away_team'])
        game_data['home_team'] = clean_team_name(game_data['home_team'])
        
        logger.info(f"Final cleaned team names for display: away='{game_data['away_team']}', home='{game_data['home_team']}'")
        return render_template('game.html', game=game_data)
    except Exception as e:
        logger.error(f"Error fetching game details: {e}")
        return "Error loading game details", 500

@app.route('/standings')
def standings():
    """Display the standings page."""
    standings_data = fetch_standings()
    return render_template('standings.html', standings=standings_data)

def clean_team_name(name):
    """
    Thoroughly clean a team name to remove any trailing numbers and extra text
    """
    # First strip out any digits and anything following digits completely
    name = re.sub(r'\d.*$', '', name).strip()
    # Also remove any digits anywhere in the string
    name = re.sub(r'\d+', '', name).strip()
    # Then remove any non-alphanumeric characters at the end (except ampersand)
    name = re.sub(r'[^A-Za-z\s&]+$', '', name).strip()
    # Finally remove any trailing whitespace
    return name.strip()

if __name__ == '__main__':
    # Development mode
    app.run(host='0.0.0.0', port=5000, debug=True)
else:
    # Production mode for PythonAnywhere
    application = app 
# Cricket Exchange - Live Cricket Scores & Analytics

A modern web application for live cricket scores, match details, and analytics powered by EntitySport API.

## Features

- **Live Matches**: Real-time scores and match updates
- **Upcoming Matches**: Schedule and fixture information  
- **Previous Matches**: Historical match results and scorecards
- **Match Dashboard**: Detailed match view with live commentary, scorecard, and player statistics
- **Responsive Design**: Works seamlessly on desktop and mobile devices
- **Real-time Updates**: Server-sent events for live score updates

## Setup Instructions

### 1. Prerequisites

- Python 3.8+
- EntitySport API credentials (access key and secret key)

### 2. Installation

```bash
# Clone or download the project
cd project

# Install dependencies
pip install -r requirements.txt
```

### 3. Configuration

Set the following environment variables:

```bash
export ENTITYSPORT_ACCESS_KEY=your_access_key_here
export ENTITYSPORT_SECRET_KEY=your_secret_key_here
```

Optional environment variables:

```bash
export ENTITYSPORT_BASE=https://restapi.entitysport.com/v2
export FLASK_DEBUG=1
export PORT=5000
export INCLUDE_COMMENTARY=1
export API_TIMEOUT=25
export TOKEN_TTL=3000
export DEFAULT_PER_PAGE=50
```

### 4. Running the Application

```bash
python app.py
```

The application will be available at `http://localhost:5000`

## API Endpoints

### Web Routes
- `/` - Home page with live and upcoming matches
- `/live` - Live matches page
- `/upcoming` - Upcoming matches page  
- `/previous` - Previous matches page
- `/dashboard` - Match details dashboard
- `/scorecard-demo` - Scorecard demo page

### API Routes
- `/api/live-matches` - Get live matches
- `/api/upcoming-matches` - Get upcoming matches
- `/api/recent-matches` - Get recent/previous matches
- `/api/match-details` - Get detailed match information
- `/api/match/<mid>/scorecard` - Get match scorecard
- `/api/match/<mid>/squads` - Get match squads
- `/api/match/<mid>/commentary` - Get match commentary
- `/api/news` - Get cricket news
- `/api/stream/live` - Server-sent events for live updates

## Project Structure

```
project/
├── app.py                 # Main Flask application
├── config.py             # Configuration settings
├── requirements.txt      # Python dependencies
├── README.md            # This file
├── templates/           # HTML templates
│   ├── index1.html      # Home page
│   ├── dashboard.html   # Match dashboard
│   ├── scores.html      # Scores page
│   └── scorecard.html   # Scorecard page
└── static/              # Static files
    ├── scorecard.css    # Scorecard styles
    └── scorecard.js     # Scorecard JavaScript
```

## Key Features Implemented

### 1. Clean Code Architecture
- Removed duplicate function definitions
- Cleaned up debug code and print statements
- Proper error handling and configuration management
- Modular code structure

### 2. Responsive Design
- Mobile-first responsive design
- Modern CSS with CSS Grid and Flexbox
- Dark theme with cricket-focused color scheme
- Smooth animations and transitions

### 3. Real-time Updates
- Server-sent events for live score updates
- Automatic refresh of live matches
- Visual indicators for score changes
- Live match highlighting

### 4. Comprehensive Match Data
- Live scores with over-by-over updates
- Detailed scorecards with batting and bowling statistics
- Match commentary and highlights
- Player statistics and performance data
- Competition standings and news

## API Integration

The application integrates with EntitySport API v2 for:
- Match data (live, upcoming, previous)
- Detailed scorecards and statistics
- Player information and squads
- Commentary and live updates
- Competition information
- Cricket news

## Browser Support

- Chrome 90+
- Firefox 88+
- Safari 14+
- Edge 90+

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

This project is for demonstration purposes. Please ensure you comply with EntitySport API terms of service.

## Support

For issues or questions:
1. Check the EntitySport API documentation
2. Verify your API credentials
3. Check browser console for errors
4. Ensure all environment variables are set correctly


# Poll System with Results Visualization (Flask)

## Quick Start

```bash
pip install -r requirements.txt
flask --app app.py init-db   # creates DB and seeds admin/admin123
flask --app app.py run
```

Open http://127.0.0.1:5000

### Credentials
- Admin: `admin`
- Password: `admin123`


## Features
- User registration/login (Flask-Login)
- Admin can create polls with multiple options
- One vote per user per poll (enforced by DB unique constraint)
- Results page shows counts and percentages + Chart.js pie chart
- Toggle poll active/inactive (admin)
- SQLite database for simplicity
- Results can be downloaded as CSV

## File Structure
```
flask_poll_app/
  app.py
  requirements.txt
  templates/
  static/
```

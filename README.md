# Job watcher

Checks UK employers' own job systems for tech spring weeks, insight days, internships and placements, and sends new
ones to my phone through a Telegram bot. I built it because the good ones can fill up within days of opening.

It's the laptop-off half of a personal app. While my laptop is on, the app does the checking. When it's off, this
does it from GitHub Actions: 42 priority firms about every 15 minutes, the rest about every hour.

## How it works

- `firms.yaml` lists the employers and which job system each one uses (Greenhouse, Workday and so on).
- `tracker/` reads each job system's public job feed. It follows robots.txt, keeps to one or two requests at a time
  per site, and skips feeds that haven't changed.
- `filters.toml` says which kinds of role are worth a message.
- `run.py` works out what's new and sends it. What it has already seen is kept on the `state` branch.

The bot's token and my chat ID are repository secrets.

## Known limitations

- GitHub's timer often runs late, and can skip a run when it's busy.
- Employers whose careers pages only work in a full browser aren't checked.
- It scores jobs with simple keyword rules, so it sometimes sends one that doesn't fit.

## Running the tests

```
pip install -r requirements.txt pytest
python -m pytest
```

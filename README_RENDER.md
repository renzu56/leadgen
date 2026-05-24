# Lead Scraper Pro – Render Web Deploy

Das ist die Web-Version ohne Eel. Sie läuft mit FastAPI + statischem Frontend und kann auf Render als Docker Web Service deployed werden.

## Schnellstart auf Render

1. ZIP entpacken.
2. Den Ordnerinhalt in ein neues GitHub-Repo hochladen.
3. Render öffnen → **New +** → **Web Service**.
4. Repo verbinden.
5. **Language: Docker** auswählen.
6. Instance: zum Testen **Free**.
7. Deploy starten.

Render nimmt den `Dockerfile` und startet automatisch:

```bash
uvicorn app:app --host 0.0.0.0 --port $PORT
```

## Wichtig

- Auf Render läuft der Browser immer headless/unsichtbar.
- Blacklist/Favoriten werden in JSON-Dateien im Container gespeichert. Bei Redeploys können sie auf Free-Hosting verloren gehen.
- Google/LinkedIn/Facebook können Captchas/Login-Walls auslösen. Für stabile Produktion wäre später ein VPS + Proxy/API sauberer.

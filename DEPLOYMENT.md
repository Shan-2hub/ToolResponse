# Deployment

## Local run

```bash
python -m pip install -r requirements-web.txt
streamlit run app.py
```

Run the automated checks and CLI evidence:

```bash
python -m pytest -q
python main.py all
```

## Render Web Service

- Runtime: Python
- Python version: 3.11.11 (pinned in .python-version)
- Plan: Free
- Region: Frankfurt
- Build command: `pip install -r requirements-web.txt`
- Start command: `streamlit run app.py --server.address 0.0.0.0 --server.port $PORT --server.headless true`
- Health check path: `/_stcore/health`

The assessment is fully local and does not require an OpenAI API key. Render Free
instances may sleep after inactivity and have ephemeral filesystems, so traces
generated through the hosted UI are temporary. The source repository contains
the committed sample traces and test evidence.

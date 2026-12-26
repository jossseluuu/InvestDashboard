"""Production entry point: `gunicorn -w 1 --threads 8 -b 0.0.0.0:5000 wsgi:application`.

Use a single worker process: the background scheduler runs inside the app process (threads scale fine).
"""

from app import create_app

application = create_app()

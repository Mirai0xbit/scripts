import os

BOT_TOKEN     = os.getenv("BOT_TOKEN", "9163628042:AAFrNmPd3YanK3wgKMx-92kUPzqofTxQduA")
ADMIN_IDS     = [int(x) for x in os.getenv("ADMIN_IDS", "7965635265").split(",") if x.strip()]
MAX_DURATION  = 600        # hard cap (seconds)
HEALTH_EVERY  = 300        # seconds between auto health checks
HEALTH_TIMEOUT = 5         # seconds per probe
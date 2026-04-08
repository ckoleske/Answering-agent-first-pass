import os
from dotenv import load_dotenv

load_dotenv()

# ── Anthropic ──────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL: str = "claude-opus-4-6"
# Responses must be short for voice; keep tokens tight
MAX_RESPONSE_TOKENS: int = 512

# ── Twilio ─────────────────────────────────────────────────────────────────────
TWILIO_ACCOUNT_SID: str = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN: str = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_PHONE_NUMBER: str = os.getenv("TWILIO_PHONE_NUMBER", "+16515550100")

# Voice used for TTS on the call (Amazon Polly neural via Twilio)
TWILIO_VOICE: str = "Polly.Joanna-Neural"
TWILIO_LANGUAGE: str = "en-US"

# ── Business ───────────────────────────────────────────────────────────────────
BUSINESS_NAME: str = "Eagan Plumbing Co."
BUSINESS_LOCATION: str = "Eagan, Minnesota"
AGENT_NAME: str = "Alex"           # Human-sounding name for the AI agent
SERVICE_AREA: str = (
    "Eagan, Apple Valley, Burnsville, Lakeville, Rosemount, "
    "and the surrounding Twin Cities metro area"
)

# Business hours (Monday=0 … Friday=4, weekends are always after-hours)
BUSINESS_HOURS_START: int = 8   # 8 AM CST
BUSINESS_HOURS_END: int = 17    # 5 PM CST

# ── Emergency contact ──────────────────────────────────────────────────────────
BUSINESS_PHONE: str = os.getenv("BUSINESS_PHONE", "+16515550100")
ON_CALL_TECH_PHONE: str = os.getenv("ON_CALL_TECH_PHONE", "+16515550101")
ON_CALL_TECH_NAME: str = os.getenv("ON_CALL_TECH_NAME", "Mike Johnson")

# ── Server ─────────────────────────────────────────────────────────────────────
BASE_URL: str = os.getenv("BASE_URL", "http://localhost:8000")
PORT: int = int(os.getenv("PORT", "8000"))

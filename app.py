"""
FastAPI web server — Twilio webhook endpoints.

Twilio calls these routes to drive the voice conversation:
  POST /voice/incoming  — new inbound call
  POST /voice/gather    — caller has spoken; SpeechResult is in the form body
  POST /voice/status    — call status updates (used to clean up sessions)
  GET  /health          — simple liveness check
"""

from __future__ import annotations

import logging
from typing import Annotated

import uvicorn
from fastapi import FastAPI, Form, Request, Response
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import Dial, Gather, Hangup, Say, VoiceResponse

from agent.agent import PlumbingAgent
from agent.session import SessionStore
from config import (
    BASE_URL,
    ON_CALL_TECH_PHONE,
    PORT,
    TWILIO_LANGUAGE,
    TWILIO_VOICE,
)
from integrations.calendar_service import MockCalendarService
from integrations.crm_service import MockCRMService

# ── Logging ────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

# ── App & shared singletons ────────────────────────────────────────────────────

app = FastAPI(title="Eagan Plumbing After-Hours Agent")

# These are module-level singletons; swap MockXxx for real integrations here.
calendar_service = MockCalendarService()
crm_service = MockCRMService(persist_path="crm_data.json")
agent = PlumbingAgent(calendar=calendar_service, crm=crm_service)
sessions = SessionStore()


# ── TwiML helpers ──────────────────────────────────────────────────────────────

def _gather_url() -> str:
    return f"{BASE_URL}/voice/gather"


def _say_and_gather(message: str) -> str:
    """
    Build TwiML that speaks `message` then waits for caller speech.
    If no speech is detected within the timeout, Twilio redirects back
    to /voice/gather with no SpeechResult, triggering the silence handler.
    """
    resp = VoiceResponse()
    gather = Gather(
        input="speech",
        action=_gather_url(),
        method="POST",
        speech_timeout="auto",
        speech_model="phone_call",
        enhanced="true",
        language=TWILIO_LANGUAGE,
    )
    gather.say(message, voice=TWILIO_VOICE, language=TWILIO_LANGUAGE)
    resp.append(gather)
    # Fallback: redirect without SpeechResult when caller is silent
    resp.redirect(_gather_url() + "?silent=1", method="POST")
    return str(resp)


def _say_and_hangup(message: str) -> str:
    """Build TwiML that speaks `message` then ends the call."""
    resp = VoiceResponse()
    resp.say(message, voice=TWILIO_VOICE, language=TWILIO_LANGUAGE)
    resp.hangup()
    return str(resp)


def _transfer_call(message: str, number: str) -> str:
    """
    Build TwiML that speaks `message` then dials `number`.
    The caller is connected to the on-call tech via a warm handoff.
    """
    resp = VoiceResponse()
    resp.say(message, voice=TWILIO_VOICE, language=TWILIO_LANGUAGE)
    resp.dial(number)
    return str(resp)


def _xml_response(twiml: str) -> Response:
    return Response(content=twiml, media_type="application/xml")


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "active_sessions": len(sessions),
        "crm": crm_service.summary() if hasattr(crm_service, "summary") else "connected",
    }


@app.post("/voice/incoming")
async def voice_incoming(
    request: Request,
    CallSid: Annotated[str, Form()] = "",
    From: Annotated[str, Form()] = "",
    To: Annotated[str, Form()] = "",
) -> Response:
    """
    Twilio hits this endpoint when a new call arrives.
    Creates a session and returns the opening greeting.
    """
    logger.info("Incoming call  CallSid=%s  From=%s  To=%s", CallSid, From, To)

    session = sessions.create(call_sid=CallSid, caller_phone=From)

    try:
        result = agent.start_call(session)
        response_text = result["response_text"]
        action = result["action"]
    except Exception:
        logger.exception("Error starting call %s", CallSid)
        twiml = _say_and_hangup(
            "We're sorry, we're experiencing a technical issue. "
            "Please call back or leave a message. Goodbye."
        )
        return _xml_response(twiml)

    twiml = _build_twiml_for_action(result, response_text, action)
    return _xml_response(twiml)


@app.post("/voice/gather")
async def voice_gather(
    request: Request,
    CallSid: Annotated[str, Form()] = "",
    From: Annotated[str, Form()] = "",
    SpeechResult: Annotated[str, Form()] = "",
    Confidence: Annotated[str, Form()] = "",
) -> Response:
    """
    Twilio hits this endpoint after the caller speaks (or times out).
    Processes the speech and returns the next TwiML response.
    """
    # Check if this is a silence/no-input redirect
    query_params = dict(request.query_params)
    silent = query_params.get("silent", "0") == "1"

    logger.info(
        "Gather  CallSid=%s  From=%s  SpeechResult=%r  Confidence=%s  silent=%s",
        CallSid,
        From,
        SpeechResult[:60] if SpeechResult else "",
        Confidence,
        silent,
    )

    session = sessions.get_or_create(CallSid, From)

    # ── Handle silence ─────────────────────────────────────────────────────────
    if not SpeechResult or silent:
        session.no_input_count += 1
        if session.no_input_count == 1:
            twiml = _say_and_gather(
                "I'm sorry, I didn't quite catch that. Could you please tell me how I can help you?"
            )
        elif session.no_input_count == 2:
            twiml = _say_and_gather(
                "I'm having a little trouble hearing you. Please go ahead and tell me what's going on."
            )
        else:
            # Third strike — end gracefully
            sessions.delete(CallSid)
            twiml = _say_and_hangup(
                "I'm not able to hear you. Please call back when you're ready, "
                "or call our main office line during business hours. Thank you, goodbye."
            )
        return _xml_response(twiml)

    # ── Reset silence counter on successful input ──────────────────────────────
    session.no_input_count = 0

    # ── Process with Claude ────────────────────────────────────────────────────
    try:
        result = agent.process_turn(session, SpeechResult)
    except Exception:
        logger.exception("Error processing turn for %s", CallSid)
        twiml = _say_and_gather(
            "I'm sorry, I ran into a technical issue. Could you please repeat what you said?"
        )
        return _xml_response(twiml)

    twiml = _build_twiml_for_action(result, result["response_text"], result["action"])

    # Clean up completed sessions
    if result["action"] in ("end", "transfer"):
        sessions.delete(CallSid)

    return _xml_response(twiml)


@app.post("/voice/status")
async def voice_status(
    request: Request,
    CallSid: Annotated[str, Form()] = "",
    CallStatus: Annotated[str, Form()] = "",
) -> PlainTextResponse:
    """
    Twilio status callback — clean up sessions for completed/failed calls.
    """
    logger.info("Call status  CallSid=%s  Status=%s", CallSid, CallStatus)
    if CallStatus in ("completed", "failed", "busy", "no-answer", "canceled"):
        sessions.delete(CallSid)
    return PlainTextResponse("OK")


# ── TwiML builder ──────────────────────────────────────────────────────────────

def _build_twiml_for_action(result: dict, response_text: str, action: str) -> str:
    """Convert an agent result dict into TwiML markup."""
    if action == "end":
        return _say_and_hangup(response_text)

    if action == "transfer":
        transfer_to = result.get("transfer_to") or ON_CALL_TECH_PHONE
        return _transfer_call(response_text, transfer_to)

    # Default: continue the conversation
    return _say_and_gather(response_text)


# ── Entrypoint ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=PORT,
        reload=False,
        log_level="info",
    )

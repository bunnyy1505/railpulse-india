"""Natural-language train status query router with live train-name extraction,
Hindi/Hinglish support, multi-turn follow-ups, and optional Gemini/OpenAI synthesis."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from app.config import Settings
from app.data.trains_catalog import TRAIN_BY_NUMBER
from app.models import AskHistoryTurn, AskResponse, TrainLiveStatus, TrainRunState, TrainSummary
from app.providers.base import ProviderError
from app.services.policy import policy_answer
from app.services.connections import check_connection
from app.services.rail_service import RailService
from app.services.journey_planner import JourneyPlanner, parse_route


MANUAL_FOLLOW_UPS_PATH = Path(__file__).resolve().parent.parent / "data" / "manual_follow_ups.json"
TRAIN_NUMBER_RE = re.compile(r"\b(\d{5})\b")
COACH_CODE_RE = re.compile(
    r"\b(ENG|LPR|SLR|VP|PC|H[1-9]|A[1-9]|B(?:1[0-9]|[1-9])|BE[1-9]|C(?:1[0-9]|[1-9])|E[1-9]|S(?:1[0-9]|[1-9]))\b",
    re.IGNORECASE,
)

# Transliterate common Hindi/Devanagari train names so /v1/trains/search hits accurately.
HINDI_TRAIN_TERMS: tuple[tuple[str, str], ...] = (
    ("वंदे भारत", "vande bharat"),
    ("वन्दे भारत", "vande bharat"),
    ("राजधानी", "rajdhani"),
    ("शताब्दी", "shatabdi"),
    ("तेलंगाना", "telangana"),
    ("चारमीनार", "charminar"),
    ("मालवा", "malwa"),
    ("हावड़ा", "howrah"),
    ("तमिलनाडु", "tamil nadu"),
    ("दुरंतो", "duronto"),
    ("दक्षिण", "dakshin"),
    ("कोरोमंडल", "coromandel"),
    ("संपर्क क्रांति", "sampark kranti"),
    ("गरीब रथ", "garib rath"),
    ("तेजस", "tejas"),
    ("मुंबई", "mumbai"),
    ("दिल्ली", "delhi"),
    ("चेन्नई", "chennai"),
    ("हैदराबाद", "hyderabad"),
    ("वाराणसी", "varanasi"),
    ("भोपाल", "bhopal"),
    ("कोलकाता", "kolkata"),
    ("बेंगलुरु", "bengaluru"),
    ("पटना", "patna"),
)

# Filler words stripped before calling live train-name search.
CONVERSATIONAL_STOPWORDS: set[str] = {
    "where", "is", "are", "was", "were", "the", "a", "an", "of", "for", "at", "in", "on", "to", "from",
    "which", "who", "whom", "whose", "why", "there", "here", "does", "coming", "leaving", "departing",
    "depart", "stopped", "halted", "number", "no", "name", "status", "live", "running", "current",
    "tell", "me", "about", "position", "location", "train", "trains", "expected", "scheduled",
    "right", "now", "today", "please", "plz", "can", "you", "check", "find", "show", "get", "track",
    "will", "when", "what", "time", "reach", "arrive", "arrival", "eta", "late", "delay", "delayed",
    "punctual", "forecast", "predict", "catch", "up", "recover", "any", "route", "stops",
    "schedule", "timetable", "stations", "halt", "platform", "pf", "next", "coach", "bogie", "rake",
    "formation", "engine", "speed", "fast", "how", "many", "much", "going", "moving", "this", "that",
    "it", "its", "my", "our", "and", "or", "with", "does", "do", "did", "has", "have", "by", "be",
    "kahan", "kaha", "hai", "hain", "batao", "bataiye", "dikhao", "ka", "ki", "ke", "mein", "kab",
    "kitna", "kitni", "abhi", "chal", "rahi", "raha", "pahunch", "pahunchegi", "stithi",
}


def detect_intent(question: str) -> str:
    q = question.lower()
    if any(w in q for w in ("platform", "pf ", "प्लेटफॉर्म", "प्लेटफार्म")):
        return "platform"
    if any(w in q for w in ("coach", "bogie", "rake", "formation", "engine position", "कोच", "डिब्बा", "बोगी")):
        return "coach"
    if any(w in q for w in ("speed", "how fast", "km/h", "kmph", "रफ्तार", "स्पीड", "कितनी तेज")):
        return "speed"
    if any(w in q for w in ("reach", "eta", "arrive", "arrival", "what time", "when will", "पहुंच", "पहुँच", "कब")):
        return "eta"
    if any(w in q for w in ("late", "delay", "on time", "punctual", "forecast", "predict", "catch up", "recover", "लेट", "देरी", "समय पर")):
        return "delay"
    if any(w in q for w in ("route", "stops", "schedule", "timetable", "stations", "halt", "स्टॉप", "रूट", "स्टेशन")):
        return "route"
    if any(w in q for w in ("list", "which train", "trains between", "find train", "search", "कौन सी ट्रेन")):
        return "search"
    return "status"


def extract_train_search_query(question: str) -> str:
    """Distill a natural-language question into a crisp train-name search query."""
    text = question
    for dev, lat in HINDI_TRAIN_TERMS:
        text = text.replace(dev, f" {lat} ")

    # Remove punctuation & Devanagari filler words
    text = re.sub(r"[^\w\s]", " ", text.lower())
    text = re.sub(r"[\u0900-\u097F]+", " ", text)

    tokens = [
        tok for tok in text.split()
        if tok not in CONVERSATIONAL_STOPWORDS and not tok.isdigit() and len(tok) >= 3
    ]

    # Avoid passing lone generic words like "express" or "superfast" without a name
    meaningful = [t for t in tokens if t not in {"express", "exp", "sf", "mail", "passenger", "special"}]
    if not meaningful:
        return ""
    # Preserve up to 3 high-signal tokens (e.g. "mumbai tejas rajdhani", "malwa express", "vande bharat")
    return " ".join(tokens[:4])


def find_mentioned_station(question: str, status: TrainLiveStatus) -> str | None:
    q = question.lower()
    for stop in status.stops:
        if re.search(rf"\b{re.escape(stop.station_code.lower())}\b", q):
            return stop.station_code
        city_token = stop.station_name.lower().replace(" jn", "").replace(" central", "").replace(" cantt", "").strip()
        if city_token and len(city_token) >= 4 and city_token in q:
            return stop.station_code
    return None


def load_manual_follow_ups() -> list[str]:
    """Load only manually authored follow-up questions from app/data/manual_follow_ups.json."""
    if not MANUAL_FOLLOW_UPS_PATH.is_file():
        return []
    try:
        raw = json.loads(MANUAL_FOLLOW_UPS_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [str(item).strip() for item in raw if isinstance(item, str) and item.strip()]
    except (OSError, ValueError):
        return []
    return []


def _format_delay_en(mins: int) -> str:
    if mins <= 5:
        return "running right on time"
    if mins < 60:
        return f"running {mins} minutes late"
    h, m = divmod(mins, 60)
    return f"running {h}h {m}m late" if m else f"running {h} hours late"


def _build_hindi_answer(
    intent: str,
    status: TrainLiveStatus,
    station_code: str | None,
    question: str = "",
) -> str:
    target_stop = next((s for s in status.stops if s.station_code == station_code), None) if station_code else None
    num = status.train_number
    name = status.train_name

    if intent == "platform":
        stop = target_stop or next((s for s in status.stops if s.station_code == status.next_station_code), None)
        if stop:
            pf = stop.platform or "अभी तय नहीं"
            return f"ट्रेन {num} ({name}) {stop.station_name} पर प्लेटफॉर्म {pf} पर आने की संभावना है।"
        return f"ट्रेन {num} ({name}) की प्लेटफॉर्म जानकारी अभी उपलब्ध नहीं है।"

    if intent == "coach":
        if not status.coach_position:
            return f"ट्रेन {num} की कोच स्थिति अभी उपलब्ध नहीं है।"
        coaches = [c.strip().upper() for c in status.coach_position.split("-") if c.strip()]
        cm = COACH_CODE_RE.search(question)
        if cm:
            wanted = cm.group(1).upper()
            if wanted in coaches:
                pos = coaches.index(wanted) + 1
                return f"ट्रेन {num} में कोच {wanted} इंजन से {pos}वें स्थान पर है (कुल {len(coaches)} कोच)।"
        return f"ट्रेन {num} में इंजन से कुल {len(coaches)} कोच हैं: {status.coach_position}।"

    if intent == "speed":
        if status.average_speed_kmph > 0:
            return f"ट्रेन {num} अभी लगभग {status.average_speed_kmph:.0f} किलोमीटर प्रति घंटे की रफ्तार से चल रही है।"
        return f"ट्रेन {num} की लाइव रफ्तार अभी उपलब्ध नहीं है।"

    if status.run_state == TrainRunState.NOT_STARTED:
        return f"ट्रेन {num} ({name}) अभी शुरू नहीं हुई है। यह {status.source_name} से तय समय पर रवाना होगी।"
    if status.run_state == TrainRunState.ARRIVED:
        return f"ट्रेन {num} ({name}) अपने गंतव्य {status.destination_name} पहुँच चुकी है।"

    if intent == "eta" and target_stop:
        eta = target_stop.expected_arrival or target_stop.expected_departure or "--"
        delay_txt = f"लगभग {target_stop.delay_minutes} मिनट देरी से" if target_stop.delay_minutes > 5 else "समय पर"
        return f"ट्रेन {num} {target_stop.station_name} लगभग {eta} बजे पहुँचेगी ({delay_txt})।"

    if intent == "delay":
        cur_txt = f"{status.current_delay_minutes} मिनट देरी से चल रही है" if status.current_delay_minutes > 5 else "समय पर चल रही है"
        pred = status.prediction
        if pred:
            return (
                f"ट्रेन {num} अभी {cur_txt}। अनुमान है कि यह {status.destination_name} पर "
                f"लगभग {pred.predicted_final_delay_minutes} मिनट देरी से पहुँचेगी।"
            )
        return f"ट्रेन {num} अभी {cur_txt}।"

    if intent == "route":
        stops_list = ", ".join(s.station_name for s in status.stops[:8])
        return f"ट्रेन {num} के मुख्य स्टॉप हैं: {stops_list}। यात्रा {status.progress_pct:.0f}% पूरी हो चुकी है।"

    delay_txt = f"{status.current_delay_minutes} मिनट लेट है।" if status.current_delay_minutes > 5 else "समय पर चल रही है।"
    nxt_txt = (
        f" अगला स्टॉप {status.next_station_name} है, अनुमानित समय {status.next_station_eta} बजे।"
        if status.next_station_name and status.next_station_eta
        else ""
    )
    return f"ट्रेन {num} ({name}) अभी {status.current_station_name or status.source_name} के पास है और {delay_txt}{nxt_txt}"


def _build_deterministic_answer(
    intent: str,
    status: TrainLiveStatus,
    station_code: str | None,
    question: str = "",
    other_matches: int = 0,
) -> str:
    pred = status.prediction
    target_stop = next((s for s in status.stops if s.station_code == station_code), None) if station_code else None
    alt_note = (
        f" I also spotted {other_matches} similar train(s) below — tap any pill if you meant a different one!"
        if other_matches > 0
        else ""
    )

    if intent == "platform":
        stop = target_stop or next((s for s in status.stops if s.station_code == status.next_station_code), None)
        if stop:
            pf = stop.platform or "TBD"
            return f"{status.train_name} ({status.train_number}) is expected on Platform {pf} at {stop.station_name}.{alt_note}"
        return f"Platform info isn't posted yet for {status.train_name} ({status.train_number}).{alt_note}"

    if intent == "coach":
        if not status.coach_position:
            return f"Coach layout isn't available right now for {status.train_name} ({status.train_number})."
        coaches = [c.strip().upper() for c in status.coach_position.split("-") if c.strip()]
        cm = COACH_CODE_RE.search(question)
        if cm:
            wanted = cm.group(1).upper()
            if wanted in coaches:
                pos = coaches.index(wanted) + 1
                return f"Coach {wanted} on {status.train_name} ({status.train_number}) is #{pos} of {len(coaches)} from the engine — scroll the Coach Position strip below to spot it."
        return f"{status.train_name} ({status.train_number}) has {len(coaches)} coaches from engine end: {status.coach_position}."

    if intent == "speed":
        if status.average_speed_kmph > 0:
            return f"{status.train_name} ({status.train_number}) is cruising at around {status.average_speed_kmph:.0f} km/h — {status.progress_pct:.0f}% of the journey is complete!"
        return f"Live speed isn't available right now for {status.train_name} ({status.run_state.value.replace('_', ' ').lower()})."

    if status.run_state == TrainRunState.NOT_STARTED:
        base = f"{status.train_name} ({status.train_number}) hasn't departed yet. {status.status_message}"
        if pred and pred.predicted_final_delay_minutes > 5:
            base += f" Forecast shows around {pred.predicted_final_delay_minutes} minutes arrival delay at {status.destination_name}."
        return base + alt_note

    if status.run_state == TrainRunState.ARRIVED:
        return f"{status.train_name} ({status.train_number}) has already reached {status.destination_name}. {status.status_message}{alt_note}"

    if intent == "eta" and target_stop:
        eta = target_stop.expected_arrival or target_stop.expected_departure or "--"
        delay_txt = _format_delay_en(target_stop.delay_minutes)
        return (
            f"{status.train_name} ({status.train_number}) should pull into {target_stop.station_name} around {eta} IST "
            f"({delay_txt}, Platform {target_stop.platform or 'TBD'}).{alt_note}"
        )

    if intent == "delay":
        cur_txt = _format_delay_en(status.current_delay_minutes)
        if pred:
            trend = (
                f"recover to about {pred.predicted_final_delay_minutes} min"
                if pred.delay_delta_minutes < -2
                else f"stretch to around {pred.predicted_final_delay_minutes} min"
                if pred.delay_delta_minutes > 2
                else f"hold near {pred.predicted_final_delay_minutes} min"
            )
            return (
                f"{status.train_name} ({status.train_number}) is currently {cur_txt}. "
                f"Our forecast expects it to {trend} by {status.destination_name} "
                f"(range {pred.uncertainty_band_minutes[0]}–{pred.uncertainty_band_minutes[1]} min, {pred.congestion_risk.lower()} congestion risk).{alt_note}"
            )
        return f"{status.train_name} ({status.train_number}) is currently {cur_txt}.{alt_note}"

    if intent == "route":
        stops_list = " → ".join(s.station_name for s in status.stops[:8])
        more = f" (+{len(status.stops) - 8} more)" if len(status.stops) > 8 else ""
        return f"{status.train_name} ({status.train_number}) covers {status.total_distance_km:.0f} km via {stops_list}{more}. It's {status.progress_pct:.0f}% through the trip right now.{alt_note}"

    # Engaging default status reply
    speed_bit = f" moving at {status.average_speed_kmph:.0f} km/h" if status.average_speed_kmph > 0 else ""
    next_bit = (
        f" Next halt is {status.next_station_name} (ETA {status.next_station_eta} IST"
        + (f", Platform {status.next_station_platform}" if status.next_station_platform else "")
        + ")."
        if status.next_station_name and status.next_station_eta
        else ""
    )
    where = status.current_station_name or status.source_name
    return (
        f"Here's the live update on {status.train_name} ({status.train_number}): "
        f"it's near {where}{speed_bit}, {_format_delay_en(status.current_delay_minutes)} "
        f"and {status.progress_pct:.0f}% done.{next_bit}{alt_note}"
    )


def _extract_context_train(
    question: str,
    explicit_train: str | None,
    history: list[AskHistoryTurn],
) -> str | None:
    m = TRAIN_NUMBER_RE.search(question)
    if m:
        return m.group(1)
    if explicit_train and re.fullmatch(r"\d{5}", explicit_train.strip()):
        return explicit_train.strip()
    for turn in reversed(history):
        hm = TRAIN_NUMBER_RE.search(turn.content)
        if hm:
            return hm.group(1)
    return None


class NaturalLanguageQueryService:
    def __init__(self, rail_service: RailService, settings: Settings) -> None:
        self.rail_service = rail_service
        self.settings = settings
        self.planner = JourneyPlanner(rail_service)

    async def answer(
        self,
        question: str,
        journey_date: str | None = None,
        train_number: str | None = None,
        history: list[AskHistoryTurn] | None = None,
        language: str = "en",
    ) -> AskResponse:
        cleaned = question.strip()
        lang = "hi" if language == "hi" else "en"
        guidance = policy_answer(cleaned, lang)
        if guidance:
            return guidance
        # Match an explicit service day and onward departure so overnight trips
        # are never silently assigned to the wrong day.
        transfer = re.fullmatch(
            r"connection ([0-9]{5}) on (\d{4}-\d{2}-\d{2}) at ([A-Z0-9]{1,8}) "
            r"leaving (\d{4}-\d{2}-\d{2} \d{2}:\d{2})(?: to ([A-Z0-9]{1,8}))?[?]?", cleaned, re.I)
        if transfer:
            number, day, station, departure, onward = transfer.groups()
            try:
                datetime.strptime(day, "%Y-%m-%d")
                result = await check_connection(self.rail_service, number, day, station.upper(),
                                                datetime.fromisoformat(departure), 20,
                                                onward.upper() if onward else None)
                margin = result["margin_minutes"]
                note = "Simulated train. " if result["simulated"] else ""
                answer = (f"{note}{station.upper()} · {result['risk'].capitalize()} · "
                          f"{margin:+d} min after a 20 min transfer. "
                          f"Estimated arrival {result['arrival'][:16].replace('T', ' ')} IST. "
                          f"Check the departure with the operator.")
                if result["alternatives"]:
                    answer += " Later departures (IST): " + ", ".join(
                        f"{option['number']} at {option['departure'][:16].replace('T', ' ')}"
                        for option in result["alternatives"])
            except (ProviderError, ValueError, OverflowError):
                answer = "I could not verify that transfer. Check the train, service day and upcoming station code."
            return AskResponse(question=cleaned, intent="connection", answer=answer, answer_source="planner")
        plan = parse_route(cleaned, journey_date)
        if plan is not None:
            return await self.planner.answer(cleaned, plan, lang)
        turns = (history or [])[-6:]
        intent = detect_intent(cleaned)

        matched_number: str | None = None
        suggestions: list[TrainSummary] = []

        # 1. Explicit 5-digit train number in message
        num_match = TRAIN_NUMBER_RE.search(cleaned)
        if num_match:
            matched_number = num_match.group(1)
        else:
            # 2. Extract train name phrase from natural sentence & query ALL-India train search!
            search_phrase = extract_train_search_query(cleaned)
            is_followup_pronoun = bool(re.search(r"\b(it|its|this train|that train|यह ट्रेन|इस ट्रेन)\b", cleaned.lower()))
            if search_phrase and not is_followup_pronoun:
                suggestions = await self.rail_service.search_trains(search_phrase, limit=6)
                if suggestions:
                    matched_number = suggestions[0].train_number

        # 3. Fallback to active train / recent chat history for follow-ups
        if not matched_number:
            matched_number = _extract_context_train(cleaned, train_number, turns)

        if not matched_number:
            msg = (
                "मैं इस संदेश से कोई ट्रेन नहीं ढूँढ पाया। कोई ट्रेन नाम (जैसे वंदे भारत, मालवा एक्सप्रेस, तेलंगाना) या 5 अंकों की ट्रेन संख्या (जैसे 12952) बताएं!"
                if lang == "hi"
                else (
                    "I couldn't spot a train in that message — try naming any Indian train "
                    "(like 'Malwa Express', 'Charminar', 'Vande Bharat', or 'Telangana Express') "
                    "or give its 5-digit number, or tap one of the popular trains below!"
                )
            )
            return AskResponse(
                question=cleaned,
                intent="search",
                answer=msg,
                answer_source="deterministic",
                suggestions=await self.rail_service.search_trains("", limit=5),
                follow_ups=load_manual_follow_ups(),
            )

        try:
            live = await self.rail_service.get_live_status(matched_number, journey_date=journey_date)
        except ProviderError as exc:
            return AskResponse(
                question=cleaned,
                intent=intent,
                answer=f"Couldn't fetch live status for train {matched_number}: {exc.message}",
                answer_source="deterministic",
                matched_train_number=matched_number,
                suggestions=suggestions[:5],
            )

        station_code = find_mentioned_station(cleaned, live)
        alt_suggestions = [s for s in suggestions if s.train_number != live.train_number][:4]
        deterministic = (
            _build_hindi_answer(intent, live, station_code, question=cleaned)
            if lang == "hi"
            else _build_deterministic_answer(
                intent, live, station_code, question=cleaned, other_matches=len(alt_suggestions)
            )
        )
        follow_ups = load_manual_follow_ups()

        llm_answer, llm_source = await self._maybe_enhance_with_llm(
            cleaned, intent, live, station_code, turns, lang, alt_suggestions
        )
        return AskResponse(
            question=cleaned,
            intent=intent,
            answer=llm_answer or deterministic,
            answer_source=llm_source if llm_answer else "deterministic",
            matched_train_number=live.train_number,
            matched_station_code=station_code,
            live_status=live,
            suggestions=alt_suggestions,
            follow_ups=follow_ups,
        )

    async def _maybe_enhance_with_llm(
        self,
        question: str,
        intent: str,
        live: TrainLiveStatus,
        station_code: str | None,
        history: list[AskHistoryTurn],
        language: str = "en",
        alt_suggestions: list[TrainSummary] | None = None,
    ) -> tuple[str | None, str]:
        provider = self.settings.active_llm_name
        if provider == "none":
            return None, "deterministic"

        grounded_context = {
            "train_number": live.train_number,
            "train_name": live.train_name,
            "run_state": live.run_state.value,
            "journey_date": live.journey_date,
            "current_delay_minutes": live.current_delay_minutes,
            "speed_kmph": live.average_speed_kmph,
            "coach_position": live.coach_position,
            "current_station": f"{live.current_station_name} ({live.current_station_code})",
            "next_station": f"{live.next_station_name} ({live.next_station_code})",
            "next_station_eta_ist": live.next_station_eta,
            "next_station_platform": live.next_station_platform,
            "progress_pct": live.progress_pct,
            "status_message": live.status_message,
            "is_demo": live.is_demo,
            "requested_station": station_code,
            "other_matching_trains": [f"{s.train_number} {s.train_name}" for s in (alt_suggestions or [])],
            "prediction": live.prediction.model_dump() if live.prediction else None,
            "stops": [
                {
                    "code": s.station_code,
                    "name": s.station_name,
                    "status": s.status.value,
                    "expected_arrival": s.expected_arrival,
                    "expected_departure": s.expected_departure,
                    "delay_min": s.delay_minutes,
                    "platform": s.platform,
                }
                for s in live.stops
            ],
        }
        history_block = "\n".join(f"{t.role.capitalize()}: {t.content}" for t in history)
        lang_rule = (
            "Respond strictly in warm, natural Hindi (Devanagari script) suitable for speaking aloud. "
            if language == "hi"
            else "Respond in warm, conversational, helpful Indian English suitable for speaking aloud (avoid markdown bold or arrows). "
        )
        prompt = (
            "You are RailPulse India's friendly railway concierge & voice assistant. "
            + lang_rule
            + "Answer in 2-3 crisp sentences strictly using the live JSON below. "
            "If other_matching_trains is non-empty, briefly mention they can tap a similar train below if they meant another one. "
            "Do not invent facts. Mention clearly if is_demo is true that data is simulated.\n\n"
            f"Intent: {intent}\n"
            + (f"Recent conversation:\n{history_block}\n\n" if history_block else "")
            + f"User question: {question}\n"
            + f"Live data: {json.dumps(grounded_context, ensure_ascii=False)}"
        )

        try:
            async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
                if provider == "gemini":
                    url = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{self.settings.gemini_model}:generateContent"
                    )
                    resp = await client.post(
                        url,
                        params={"key": self.settings.gemini_api_key},
                        json={"contents": [{"parts": [{"text": prompt}]}]},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                        if text:
                            return text, f"llm:gemini:{self.settings.gemini_model}"
                elif provider == "openai":
                    resp = await client.post(
                        f"{self.settings.openai_base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
                        json={
                            "model": self.settings.openai_model,
                            "messages": [{"role": "user", "content": prompt}],
                            "temperature": 0.3,
                            "max_tokens": 220,
                        },
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        text = data["choices"][0]["message"]["content"].strip()
                        if text:
                            return text, f"llm:openai:{self.settings.openai_model}"
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return None, "deterministic"

        return None, "deterministic"


__all__ = [
    "NaturalLanguageQueryService",
    "TRAIN_BY_NUMBER",
    "detect_intent",
    "extract_train_search_query",
    "find_mentioned_station",
]

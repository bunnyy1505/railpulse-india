"""Natural-language train status query router with multi-turn follow-ups & optional Gemini/OpenAI synthesis."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

from app.config import Settings
from app.data.trains_catalog import TRAIN_BY_NUMBER, search_catalog
from app.models import AskHistoryTurn, AskResponse, TrainLiveStatus, TrainRunState
from app.providers.base import ProviderError
from app.services.rail_service import RailService


MANUAL_FOLLOW_UPS_PATH = Path(__file__).resolve().parent.parent / "data" / "manual_follow_ups.json"
TRAIN_NUMBER_RE = re.compile(r"\b(\d{5})\b")
COACH_CODE_RE = re.compile(r"\b(ENG|LPR|SLR|VP|PC|H[1-9]|A[1-9]|B(?:1[0-9]|[1-9])|BE[1-9]|C(?:1[0-9]|[1-9])|E[1-9]|S(?:1[0-9]|[1-9]))\b", re.IGNORECASE)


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
    return f"ट्रेन {num} अभी {status.current_station_name or status.source_name} के पास है और {delay_txt}{nxt_txt}"


def _build_deterministic_answer(
    intent: str,
    status: TrainLiveStatus,
    station_code: str | None,
    question: str = "",
) -> str:
    pred = status.prediction
    target_stop = next((s for s in status.stops if s.station_code == station_code), None) if station_code else None

    if intent == "platform":
        stop = target_stop or next((s for s in status.stops if s.station_code == status.next_station_code), None)
        if stop:
            pf = stop.platform or "TBD"
            return f"For {status.train_number} {status.train_name}, expected platform at {stop.station_name} ({stop.station_code}) is **PF {pf}**."
        return f"Platform info isn't available yet for {status.train_number} {status.train_name}."

    if intent == "coach":
        if not status.coach_position:
            return f"Coach composition isn't available right now for {status.train_number} {status.train_name}."
        coaches = [c.strip().upper() for c in status.coach_position.split("-") if c.strip()]
        cm = COACH_CODE_RE.search(question)
        if cm:
            wanted = cm.group(1).upper()
            if wanted in coaches:
                pos = coaches.index(wanted) + 1
                return f"Coach {wanted} on {status.train_number} is at position #{pos} out of {len(coaches)} from the engine ({status.coach_position})."
        return f"{status.train_number} has {len(coaches)} coaches from engine end: {status.coach_position}."

    if intent == "speed":
        if status.average_speed_kmph > 0:
            return f"{status.train_number} {status.train_name} is currently moving at roughly {status.average_speed_kmph:.1f} km/h ({status.progress_pct:.1f}% of the journey complete)."
        return f"Live speed isn't currently reported for {status.train_number} ({status.run_state.value.replace('_', ' ').lower()})."

    if status.run_state == TrainRunState.NOT_STARTED:
        base = f"{status.train_number} {status.train_name} has not started yet. {status.status_message}"
        if pred and pred.predicted_final_delay_minutes > 5:
            base += f" AI forecast expects ~{pred.predicted_final_delay_minutes} min arrival delay at {status.destination_name}."
        return base

    if status.run_state == TrainRunState.ARRIVED:
        return f"{status.train_number} {status.train_name} has already completed its run. {status.status_message}"

    if intent == "eta" and target_stop:
        eta = target_stop.expected_arrival or target_stop.expected_departure or "--"
        delay_txt = (
            f"roughly {target_stop.delay_minutes} min late"
            if target_stop.delay_minutes > 5
            else "on time"
        )
        return (
            f"{status.train_number} {status.train_name} is expected at {target_stop.station_name} "
            f"({target_stop.station_code}) around {eta} IST ({delay_txt}, platform {target_stop.platform or 'TBD'})."
        )

    if intent == "delay":
        cur_txt = (
            f"on time ({status.current_delay_minutes} min)"
            if status.current_delay_minutes <= 5
            else f"delayed by {status.current_delay_minutes} min"
        )
        if pred:
            trend = (
                f"recover to ~{pred.predicted_final_delay_minutes} min"
                if pred.delay_delta_minutes < -2
                else f"reach ~{pred.predicted_final_delay_minutes} min"
                if pred.delay_delta_minutes > 2
                else f"stay near ~{pred.predicted_final_delay_minutes} min"
            )
            return (
                f"{status.train_number} {status.train_name} is currently {cur_txt}. "
                f"AI forecast ({pred.model_version}) projects it will {trend} at {status.destination_name} "
                f"(band {pred.uncertainty_band_minutes[0]}–{pred.uncertainty_band_minutes[1]} min, {pred.congestion_risk} congestion risk)."
            )
        return f"{status.train_number} {status.train_name} is currently {cur_txt}."

    if intent == "route":
        stops_list = " → ".join(f"{s.station_code}" for s in status.stops)
        return (
            f"{status.train_number} {status.train_name} runs {status.total_distance_km:.0f} km: {stops_list}. "
            f"Currently {status.progress_pct:.0f}% complete near {status.current_station_name or status.source_name}."
        )

    next_part = (
        f" Next stop: {status.next_station_name} ({status.next_station_code}) ETA {status.next_station_eta} IST."
        if status.next_station_name and status.next_station_eta
        else ""
    )
    delay_part = (
        f"Running delayed by {status.current_delay_minutes} min."
        if status.current_delay_minutes > 5
        else "Running on time."
    )
    return f"{status.train_number} {status.train_name}: {status.status_message} {delay_part}{next_part}"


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
        turns = (history or [])[-6:]
        intent = detect_intent(cleaned)

        suggestions = await self.rail_service.search_trains(cleaned, limit=5)
        # Prefer explicit 5-digit match -> train name match in question -> active/history context.
        matched_number: str | None = None
        num_match = TRAIN_NUMBER_RE.search(cleaned)
        if num_match:
            matched_number = num_match.group(1)
        elif not re.search(r"\b(it|its|this train|that train)\b", cleaned.lower()):
            catalog_hits = search_catalog(cleaned, limit=1)
            if catalog_hits and any(
                tok in catalog_hits[0].train_name.lower() or tok in " ".join(catalog_hits[0].aliases).lower()
                for tok in cleaned.lower().split()
                if len(tok) >= 4 and tok not in {"from", "with", "what", "when", "where", "will", "this", "that", "time", "late", "next", "stop", "stops", "show", "coach", "fast", "speed", "platform"}
            ):
                matched_number = catalog_hits[0].train_number

        if not matched_number:
            matched_number = _extract_context_train(cleaned, train_number, turns)

        if not matched_number and suggestions:
            matched_number = suggestions[0].train_number

        if not matched_number:
            msg = (
                "कृपया 5 अंकों की ट्रेन संख्या (जैसे 12952 या 22436) या ट्रेन का नाम बताएं।"
                if lang == "hi"
                else (
                    "I couldn't pinpoint a specific train from that message. Try mentioning a 5-digit train number "
                    "(like 12952 or 22436) or a train/route name such as 'Mumbai Rajdhani' or 'Vande Bharat'."
                )
            )
            return AskResponse(
                question=cleaned,
                intent="search",
                answer=msg,
                answer_source="deterministic",
                suggestions=await self.rail_service.search_trains("", limit=4),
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
                suggestions=suggestions,
            )

        station_code = find_mentioned_station(cleaned, live)
        deterministic = (
            _build_hindi_answer(intent, live, station_code, question=cleaned)
            if lang == "hi"
            else _build_deterministic_answer(intent, live, station_code, question=cleaned)
        )
        follow_ups = load_manual_follow_ups()

        llm_answer, llm_source = await self._maybe_enhance_with_llm(cleaned, intent, live, station_code, turns, lang)
        if llm_answer:
            return AskResponse(
                question=cleaned,
                intent=intent,
                answer=llm_answer,
                answer_source=llm_source,
                matched_train_number=live.train_number,
                matched_station_code=station_code,
                live_status=live,
                suggestions=suggestions[:4],
                follow_ups=follow_ups,
            )

        return AskResponse(
            question=cleaned,
            intent=intent,
            answer=deterministic,
            answer_source="deterministic",
            matched_train_number=live.train_number,
            matched_station_code=station_code,
            live_status=live,
            suggestions=suggestions[:4],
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
            "Respond strictly in natural, clear Hindi (Devanagari script). Write station names clearly and keep numbers easy to read aloud. "
            if language == "hi"
            else "Respond in natural, conversational Indian English suitable for reading aloud (avoid markdown bold or arrows). "
        )
        prompt = (
            "You are RailPulse India's concise railway voice assistant. "
            + lang_rule
            + "Answer the user's question (taking prior conversation context into account for follow-ups) "
            "in 2-3 clear sentences strictly using the live JSON data below. "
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
                            "temperature": 0.2,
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


__all__ = ["NaturalLanguageQueryService", "TRAIN_BY_NUMBER", "detect_intent", "find_mentioned_station"]

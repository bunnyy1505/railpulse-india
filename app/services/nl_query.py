"""Natural-language train status query router with optional Gemini / OpenAI grounded synthesis."""

from __future__ import annotations

import json
import re

import httpx

from app.config import Settings
from app.data.trains_catalog import TRAIN_BY_NUMBER, search_catalog
from app.models import AskResponse, TrainLiveStatus, TrainRunState
from app.providers.base import ProviderError
from app.services.rail_service import RailService


TRAIN_NUMBER_RE = re.compile(r"\b(\d{5})\b")


def detect_intent(question: str) -> str:
    q = question.lower()
    if any(w in q for w in ("reach", "eta", "arrive", "arrival", "what time", "when will")):
        return "eta"
    if any(w in q for w in ("late", "delay", "on time", "punctual", "forecast", "predict")):
        return "delay"
    if any(w in q for w in ("route", "stops", "schedule", "timetable", "stations", "halt")):
        return "route"
    if any(w in q for w in ("list", "which train", "trains between", "find train", "search")):
        return "search"
    return "status"


def find_mentioned_station(question: str, status: TrainLiveStatus) -> str | None:
    q = question.lower()
    # Check exact station codes (e.g., BRC, CNB) or full station name words
    for stop in status.stops:
        if re.search(rf"\b{re.escape(stop.station_code.lower())}\b", q):
            return stop.station_code
        city_token = stop.station_name.lower().replace(" jn", "").replace(" central", "").replace(" cantt", "").strip()
        if city_token and len(city_token) >= 4 and city_token in q:
            return stop.station_code
    return None


def _build_deterministic_answer(intent: str, status: TrainLiveStatus, station_code: str | None) -> str:
    pred = status.prediction
    target_stop = next((s for s in status.stops if s.station_code == station_code), None) if station_code else None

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

    # Default: status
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


class NaturalLanguageQueryService:
    def __init__(self, rail_service: RailService, settings: Settings) -> None:
        self.rail_service = rail_service
        self.settings = settings

    async def answer(self, question: str, journey_date: str | None = None) -> AskResponse:
        cleaned = question.strip()
        intent = detect_intent(cleaned)

        num_match = TRAIN_NUMBER_RE.search(cleaned)
        matched_number: str | None = num_match.group(1) if num_match else None
        suggestions = await self.rail_service.search_trains(cleaned, limit=5)

        if not matched_number and suggestions:
            matched_number = suggestions[0].train_number

        if not matched_number:
            catalog_fallback = search_catalog("rajdhani", limit=3)
            return AskResponse(
                question=cleaned,
                intent="search",
                answer=(
                    "I couldn't pinpoint a specific train from that message. Try mentioning a 5-digit train number "
                    "(like 12952 or 22436) or a train/route name such as 'Mumbai Rajdhani' or 'Vande Bharat'."
                ),
                answer_source="deterministic",
                suggestions=[
                    s for s in await self.rail_service.search_trains("", limit=4)
                ]
                if catalog_fallback
                else [],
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
        deterministic = _build_deterministic_answer(intent, live, station_code)

        llm_answer, llm_source = await self._maybe_enhance_with_llm(cleaned, intent, live, station_code)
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
        )

    async def _maybe_enhance_with_llm(
        self,
        question: str,
        intent: str,
        live: TrainLiveStatus,
        station_code: str | None,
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
            "current_station": f"{live.current_station_name} ({live.current_station_code})",
            "next_station": f"{live.next_station_name} ({live.next_station_code})",
            "next_station_eta_ist": live.next_station_eta,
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
        prompt = (
            "You are RailPulse India's concise railway assistant. "
            "Answer the user's question in 2-3 clear sentences strictly using the live JSON data below. "
            "Do not invent facts. Mention clearly if is_demo is true that data is simulated.\n\n"
            f"Intent: {intent}\n"
            f"User question: {question}\n"
            f"Live data: {json.dumps(grounded_context, ensure_ascii=False)}"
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


# Re-export catalog helper for quick CLI/test imports
__all__ = ["NaturalLanguageQueryService", "TRAIN_BY_NUMBER", "detect_intent", "find_mentioned_station"]

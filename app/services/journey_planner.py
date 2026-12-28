"""A bounded LangGraph workflow for direct trains. No LLM or booking permissions."""

from datetime import date, datetime, timedelta
import re
from typing import TypedDict

from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph

from app.config import IST
from app.data.stations import primary_hub
from app.models import AskResponse, BetweenStationsResponse
from app.providers.base import ProviderError
from app.services.rail_service import RailService


class Plan(TypedDict, total=False):
    origin: str
    destination: str
    day: str | None
    result: BetweenStationsResponse
    error: str


ROUTE = re.compile(
    r"(?:(?:show me |find |list )?(?:the )?(?:fastest |direct )?(?:trains? |journey )?(?:from )?"
    r"|plan (?:a )?(?:trip|journey) from )"
    r"([a-z][a-z .'-]{0,49}?) (?:to|se|से) ([a-z][a-z .'-]{0,49}?)"
    r"(?: (?:tak|तक))?(?: (?:on )?(today|tomorrow|आज|कल|\d{4}-\d{2}-\d{2}))?",
    re.I,
)


def parse_route(question: str, requested_date: str | None) -> Plan | None:
    text = " ".join(question.rstrip("?.!। ").split())
    if re.search(r"\b\d{5}\b", text):
        return None
    match = ROUTE.fullmatch(text)
    if not match:
        return None
    origin, destination, day = match.groups()
    day = (day or requested_date or "").lower()
    if day in {"today", "tomorrow", "आज", "कल"}:
        day = (datetime.now(IST).date() + timedelta(days=int(day in {"tomorrow", "कल"}))).isoformat()
    try:
        return Plan(origin=origin, destination=destination, day=date.fromisoformat(day).isoformat() if day else None)
    except ValueError:
        return Plan(error="date")


class JourneyPlanner:
    def __init__(self, rail: RailService):
        self.rail = rail
        self.search = StructuredTool.from_function(
            coroutine=rail.find_trains_between, name="direct_trains",
            description="Look up scheduled trains between two station codes by origin service date.",
        )
        graph = StateGraph(Plan)
        graph.add_node("stations", self.stations)
        graph.add_node("timetable", self.timetable)
        graph.add_edge(START, "stations")
        graph.add_conditional_edges("stations", lambda state: END if state.get("error") else "timetable",
                                    [END, "timetable"])
        graph.add_edge("timetable", END)
        self.graph = graph.compile()

    async def stations(self, state: Plan) -> Plan:
        if state.get("error"):
            return {"error": state["error"]}
        codes = []
        for raw in (state["origin"], state["destination"]):
            options = await self.rail.search_stations(raw)
            matches = [s.code for s in options if raw.lower() in (s.code.lower(), s.name.lower())]
            preferred = primary_hub(raw)
            if len(matches) == 1:
                codes.append(matches[0])
            elif preferred:
                codes.append(preferred)
            else:
                return {"error": "station"}
        if codes[0] == codes[1]:
            return {"error": "station"}
        return {"origin": codes[0], "destination": codes[1]}

    async def timetable(self, state: Plan) -> Plan:
        try:
            result = await self.search.ainvoke({
                "from_station": state["origin"], "to_station": state["destination"],
                "journey_date": state["day"],
            })
            return {"result": result}
        except ProviderError:
            return {"error": "provider"}

    async def answer(self, question: str, plan: Plan, language: str) -> AskResponse:
        state = await self.graph.ainvoke(plan)
        hi = language == "hi"
        if state.get("error"):
            messages = {
                "date": ("Use a valid date in YYYY-MM-DD format.", "सही तारीख YYYY-MM-DD में लिखें।"),
                "station": ("Please use two different station codes, e.g. NDLS to MMCT.",
                            "दो अलग स्टेशन कोड लिखें, जैसे NDLS से MMCT तक।"),
                "provider": ("Timetable unavailable. Try again later.", "समय सारणी अभी उपलब्ध नहीं है।"),
            }
            return AskResponse(question=question, intent="journey_plan", answer_source="planner",
                               answer=messages[state["error"]][int(hi)])

        data = state["result"]
        choices = sorted(data.trains, key=lambda t: (t.duration_minutes or float("inf"), t.departure_time))[:3]
        title = f"{data.from_code} → {data.to_code}"
        if state["day"]:
            title += f" · {state['day']}"
        if data.is_demo or data.data_source.startswith("demo"):
            title += " (डेमो)" if hi else " (demo)"
        if not choices:
            body = "कोई सीधी ट्रेन नहीं मिली।" if hi else "No direct trains found."
        else:
            rows = []
            for train in choices:
                overnight = train.to_day - train.from_day
                suffix = f" (+{overnight}d)" if overnight > 0 else ""
                duration = train.duration_minutes
                elapsed = f" · {duration // 60}h {duration % 60}m" if duration else ""
                rows.append(f"{train.train_number} {train.departure_time} → {train.arrival_time}{suffix}{elapsed}")
            body = ("सीधी ट्रेनें · " if hi else "Direct trains · ") + " | ".join(rows)
        return AskResponse(question=question, intent="journey_plan", answer_source=data.data_source,
                           answer=f"{title}. {body}", journey_options=choices, service_date=state["day"])

"""Retrieve reviewed IRCTC guidance. Keep all claims and links outside model output."""

import re
from dataclasses import dataclass

from app.models import AskResponse

RULES = "https://contents.irctc.co.in/en/RefundCancellationRules.pdf"
BOARDING = "https://contents.irctc.co.in/en/boardingPointChange.html"


@dataclass(frozen=True)
class Passage:
    source: str
    match: str
    english: str
    hindi: str


# Short summaries, reviewed 2027-01-01. Recheck the source when updating these entries.
GUIDE = (
    Passage(BOARDING, r"boarding (?:point|station).*(?:change|edit|switch)|(?:change|switch|edit|changing).*boarding|बोर्डिंग.*बदल",
            "IRCTC allows one boarding-point change for eligible e-tickets. After the change, the original boarding point is no longer valid. Check eligibility and the cutoff before changing.",
            "पात्र ई-टिकट में बोर्डिंग स्टेशन एक बार बदल सकते हैं। बदलाव के बाद पुराने स्टेशन से चढ़ने का अधिकार नहीं रहता। पहले पात्रता और समय सीमा जाँचें।"),
    Passage(RULES, r"(?:(?:debited|deducted|charged).*(?:no ticket|not issued|failed|not booked)|payment failed|failed payment|पैसे कट|राशि कट)",
            "If payment was taken but no ticket was issued, IRCTC describes a refund of fare and convenience fee. Bank charges may differ. Check your transaction history before booking again.",
            "पैसे कटने पर टिकट जारी नहीं हुआ तो IRCTC के अनुसार किराया और सुविधा शुल्क वापस मिलते हैं। बैंक शुल्क अलग हो सकते हैं। दोबारा बुक करने से पहले लेनदेन जाँचें।"),
    Passage(RULES, r"(?:late|delay|देरी|लेट).*(?:refund|tdr|रिफंड)|(?:refund|tdr|रिफंड).*(?:late|delay|देरी|लेट)",
            "For an e-ticket, if your train is over three hours late at your boarding station and you do not travel, check section 6 immediately. It requires filing the TDR online before the actual departure. A forecast alone cannot establish eligibility.",
            "ई-टिकट पर ट्रेन आपके बोर्डिंग स्टेशन पर तीन घंटे से अधिक देरी से हो और आप यात्रा न करें तो धारा 6 जाँचें। वास्तविक प्रस्थान से पहले ऑनलाइन TDR भरना ज़रूरी है। सिर्फ़ अनुमान से पात्रता तय नहीं होती।"),
    Passage(RULES, r"refund|\btdr\b|cancellation (?:rules|charges|fee)|cancel.*ticket|ticket.*cancel|रिफंड|टिकट.*रद्द",
            "For e-tickets, check the online cancellation or TDR procedure. Deductions and deadlines depend on the ticket status and timing. RailPulse cannot determine your refund amount or file a claim.",
            "ई-टिकट के लिए ऑनलाइन रद्द करने या TDR भरने की प्रक्रिया जाँचें। कटौती और समय सीमा टिकट की स्थिति और समय पर निर्भर हैं। RailPulse दावा जमा नहीं कर सकता।"),
)


def policy_answer(question: str, language: str) -> AskResponse | None:
    text = " ".join(question.lower().split())
    for entry in GUIDE:
        if re.search(entry.match, text):
            answer = entry.hindi if language == "hi" else entry.english
            reminder = "नवीनतम नियम IRCTC पर जाँचें।" if language == "hi" else "Verify current rules with IRCTC."
            return AskResponse(question=question, intent="policy", answer_source="IRCTC guidance",
                               answer=f"{answer} {reminder}", policy_url=entry.source)
    return None

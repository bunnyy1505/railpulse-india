/*
 * RailPulse India — Multilingual Browser-Native Voice Assistant (EN / हिन्दी)
 * Features:
 *   - Language toggle: English (en-IN) <-> Hindi (hi-IN) for both STT & TTS
 *   - Smart neural voice ranking (prefers Microsoft Natural / Online / Google voices over robotic OS defaults)
 *   - Optional manual voice selector persisted in localStorage
 *   - Railway pronunciation engine (reads 12952 digit-by-digit, expands Jn/PF/km/h/station codes)
 */
(() => {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const HAS_STT = typeof SpeechRecognition === "function";
  const HAS_TTS = typeof window.speechSynthesis === "object" && window.speechSynthesis !== null;

  let recognition = null;
  let activeBtn = null;
  let activeInput = null;
  let listening = false;
  let voiceRepliesEnabled = localStorage.getItem("railpulse-voice-tts") !== "off";
  let currentLang = localStorage.getItem("railpulse-voice-lang") === "hi" ? "hi" : "en";
  let chosenVoiceURI = {
    en: localStorage.getItem("railpulse-voice-uri-en") || "",
    hi: localStorage.getItem("railpulse-voice-uri-hi") || "",
  };

  const STATION_PRONUNCIATION_EN = {
    NDLS: "New Delhi",
    MMCT: "Mumbai Central",
    CSMT: "Mumbai C S M T",
    BVI: "Borivali",
    BRC: "Vadodara Junction",
    RTM: "Ratlam Junction",
    KOTA: "Kota Junction",
    ST: "Surat",
    HWH: "Howrah Junction",
    CNB: "Kanpur Central",
    PRYJ: "Prayagraj Junction",
    DDU: "Deen Dayal Upadhyaya Junction",
    BSB: "Varanasi Junction",
    BPL: "Bhopal Junction",
    NGP: "Nagpur Junction",
    BZA: "Vijayawada Junction",
    MAS: "Chennai Central",
    SC: "Secunderabad Junction",
    HYB: "Hyderabad",
    SBC: "Bengaluru City",
    VSKP: "Visakhapatnam",
    BBS: "Bhubaneswar",
    KGP: "Kharagpur Junction",
    AGC: "Agra Cantt",
    GWL: "Gwalior Junction",
    VGLJ: "Jhansi Junction",
    MTJ: "Mathura Junction",
    RKMP: "Rani Kamalapati",
    NAD: "Nagda Junction",
    UJN: "Ujjain Junction",
    INDB: "Indore Junction",
  };

  function $(id) {
    return document.getElementById(id);
  }

  function cleanForSpeech(text, lang) {
    let out = String(text || "")
      .replace(/\*\*/g, "")
      .replace(/`/g, "")
      .replace(/\([^)]*heuristic[^)]*\)/gi, "")
      .replace(/\([^)]*ridge[^)]*\)/gi, "");

    // Read 5-digit train numbers digit-by-digit ("1 2 9 5 2") instead of "twelve thousand nine hundred fifty-two".
    out = out.replace(/\b(\d{5})\b/g, (num) => num.split("").join(" "));

    if (lang === "hi") {
      return out
        .replace(/\s*→\s*/g, " से ")
        .replace(/\bPF\s*(\d+)/gi, "प्लेटफॉर्म $1")
        .replace(/\bIST\b/g, "")
        .replace(/\bETA\b/gi, "अनुमानित समय")
        .replace(/\bkm\/h\b/gi, "किलोमीटर प्रति घंटा")
        .replace(/\bkm\b/gi, "किलोमीटर")
        .replace(/\bmin(s|utes)?\b/gi, "मिनट")
        .replace(/\s+/g, " ")
        .trim();
    }

    // English pronunciation cleanup
    out = out
      .replace(/\s*→\s*/g, " to ")
      .replace(/\bPF\s*(\d+)/gi, "Platform $1")
      .replace(/\bJn\.?\b/g, "Junction")
      .replace(/\bStn\.?\b/g, "Station")
      .replace(/\bkm\/h\b/gi, "kilometers per hour")
      .replace(/\bkmph\b/gi, "kilometers per hour")
      .replace(/\bkm\b/gi, "kilometers")
      .replace(/\bETA\b/gi, "estimated arrival")
      .replace(/\bTBD\b/gi, "to be announced")
      .replace(/\bIST\b/g, "")
      .replace(/\bmin\b/gi, "minutes")
      .replace(/\b(\d+)\s*h\s*(\d+)\s*m\b/gi, "$1 hours $2 minutes")
      .replace(/\+(\d+)m\b/g, "$1 minutes late")
      .replace(/\b(\d{2}):(\d{2})\b/g, (_, hh, mm) => {
        const h = parseInt(hh, 10);
        const period = h >= 12 ? "PM" : "AM";
        const h12 = h % 12 === 0 ? 12 : h % 12;
        return mm === "00" ? `${h12} ${period}` : `${h12}:${mm} ${period}`;
      });

    // Replace bare uppercase station codes with full spoken names
    out = out.replace(/\b([A-Z]{2,4})\b/g, (code) => STATION_PRONUNCIATION_EN[code] || code);
    // Remove duplicate "(New Delhi)" right after "New Delhi"
    out = out.replace(/\b([A-Za-z ]{3,28})\s*\(\s*\1\s*\)/gi, "$1");
    return out.replace(/\s+/g, " ").trim();
  }

  function scoreVoice(voice, lang) {
    const name = (voice.name || "").toLowerCase();
    const vlang = (voice.lang || "").toLowerCase();
    let score = 0;

    if (lang === "hi") {
      if (vlang === "hi-in") score += 100;
      else if (vlang.startsWith("hi")) score += 80;
      else return -100;
    } else {
      if (vlang === "en-in") score += 95;
      else if (vlang === "en-gb") score += 62;
      else if (vlang === "en-us") score += 55;
      else if (vlang.startsWith("en-")) score += 40;
      else return -100;
    }

    // Strongly prefer neural / natural / Google voices over robotic local OS defaults
    if (name.includes("natural")) score += 65;
    if (name.includes("online")) score += 45;
    if (name.includes("neural")) score += 45;
    if (name.includes("swara") || name.includes("neerja") || name.includes("madhur") || name.includes("prabhat")) score += 35;
    if (name.includes("google")) score += 40;
    if (name.includes("enhanced") || name.includes("premium") || name.includes("siri")) score += 35;
    if (name.includes("aria") || name.includes("jenny") || name.includes("sonia")) score += 25;

    // Penalize legacy robotic desktop voices
    if (name.includes("david") || name.includes("mark") || name.includes("zira") || name.includes("espeak")) score -= 35;
    if (name.includes("compact")) score -= 25;

    return score;
  }

  function getRankedVoices(lang) {
    if (!HAS_TTS) return [];
    const voices = window.speechSynthesis.getVoices() || [];
    return voices
      .map((v) => ({ v, score: scoreVoice(v, lang) }))
      .filter((item) => item.score > -50)
      .sort((a, b) => b.score - a.score)
      .map((item) => item.v);
  }

  function pickPreferredVoice(lang) {
    const ranked = getRankedVoices(lang);
    const savedUri = chosenVoiceURI[lang];
    if (savedUri) {
      const exact = ranked.find((v) => v.voiceURI === savedUri);
      if (exact) return exact;
    }
    return ranked[0] || null;
  }

  function populateVoiceSelector() {
    const select = $("voice-select");
    if (!select || !HAS_TTS) return;
    const ranked = getRankedVoices(currentLang);
    select.replaceChildren();

    if (!ranked.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = currentLang === "hi" ? "Default Hindi" : "Default English";
      select.appendChild(opt);
      return;
    }

    const active = pickPreferredVoice(currentLang);
    ranked.slice(0, 12).forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v.voiceURI;
      const cleanName = v.name
        .replace(/^Microsoft\s+/i, "")
        .replace(/\s*-\s*English\s*\([^)]+\)/i, "")
        .replace(/\s*-\s*Hindi\s*\([^)]+\)/i, "")
        .replace(/\(Natural\)/i, "★");
      opt.textContent = `${cleanName} (${v.lang})`;
      if (active && v.voiceURI === active.voiceURI) opt.selected = true;
      select.appendChild(opt);
    });
  }

  function setSpeakingUI(speaking) {
    const stopBtn = $("voice-stop-btn");
    if (stopBtn) stopBtn.classList.toggle("hidden", !speaking && !listening);
    const pill = $("voice-status-bar");
    if (pill && !listening) {
      if (speaking) {
        pill.classList.remove("hidden");
        pill.classList.add("speaking");
        $("voice-status-text").textContent = currentLang === "hi" ? "उत्तर सुनाया जा रहा है…" : "Speaking reply…";
      } else {
        pill.classList.add("hidden");
        pill.classList.remove("speaking");
      }
    }
  }

  function stopSpeaking() {
    if (HAS_TTS) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore browser quirks
      }
    }
    setSpeakingUI(false);
  }

  function speak(text, langOverride) {
    if (!HAS_TTS || !voiceRepliesEnabled || !text) return;
    const lang = langOverride || currentLang;
    stopSpeaking();
    try {
      const utter = new SpeechSynthesisUtterance(cleanForSpeech(text, lang));
      const voice = pickPreferredVoice(lang);
      if (voice) {
        utter.voice = voice;
        utter.lang = voice.lang;
      } else {
        utter.lang = lang === "hi" ? "hi-IN" : "en-IN";
      }
      // Slightly measured pace dramatically improves Indian station & number clarity
      utter.rate = lang === "hi" ? 0.94 : 0.93;
      utter.pitch = 1.0;
      utter.onstart = () => setSpeakingUI(true);
      utter.onend = () => setSpeakingUI(false);
      utter.onerror = () => setSpeakingUI(false);
      window.speechSynthesis.speak(utter);
    } catch {
      setSpeakingUI(false);
    }
  }

  function setListeningUI(on, labelText) {
    listening = on;
    const bar = $("voice-status-bar");
    const txt = $("voice-status-text");
    if (bar) {
      bar.classList.toggle("hidden", !on);
      bar.classList.toggle("listening", on);
      bar.classList.remove("speaking");
    }
    const stopBtn = $("voice-stop-btn");
    if (stopBtn) stopBtn.classList.toggle("hidden", !on);
    if (txt && labelText) txt.textContent = labelText;

    document.querySelectorAll(".voice-mic-btn").forEach((btn) => {
      const isActive = on && btn === activeBtn;
      btn.classList.toggle("listening", isActive);
      btn.setAttribute("aria-pressed", String(isActive));
    });
  }

  function stopListening() {
    if (recognition) {
      try {
        recognition.stop();
      } catch {
        // Ignore if already stopped
      }
    }
    setListeningUI(false);
    activeBtn = null;
    activeInput = null;
  }

  function startListening(btn, targetInput, onFinalTranscript) {
    if (!HAS_STT) {
      if (typeof window.showRailPulseNotice === "function") {
        window.showRailPulseNotice("Voice input requires Chrome, Edge, or Safari with microphone access.");
      }
      return;
    }

    if (listening && activeBtn === btn) {
      stopListening();
      return;
    }

    stopSpeaking();
    if (listening) stopListening();

    activeBtn = btn;
    activeInput = targetInput;

    recognition = new SpeechRecognition();
    recognition.lang = currentLang === "hi" ? "hi-IN" : "en-IN";
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;

    let finalText = "";

    recognition.onstart = () => {
      setListeningUI(
        true,
        currentLang === "hi" ? "सुन रहा हूँ… अपना प्रश्न बोलें" : "Listening… speak your train question"
      );
    };

    recognition.onresult = (event) => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const transcript = event.results[i][0].transcript;
        if (event.results[i].isFinal) {
          finalText += transcript;
        } else {
          interim += transcript;
        }
      }
      const combined = (finalText + interim).trim();
      if (activeInput && combined) activeInput.value = combined;
      const txt = $("voice-status-text");
      if (txt && combined) txt.textContent = `“${combined}”`;
    };

    recognition.onerror = (event) => {
      const err = event.error || "unknown";
      stopListening();
      if (err === "not-allowed" || err === "service-not-allowed") {
        if (typeof window.showRailPulseNotice === "function") {
          window.showRailPulseNotice("Microphone permission denied. Allow mic access in your browser to use voice mode.");
        }
      }
    };

    recognition.onend = () => {
      const transcript = (finalText || (activeInput ? activeInput.value : "")).trim();
      const cb = onFinalTranscript;
      setListeningUI(false);
      activeBtn = null;
      activeInput = null;
      if (transcript.length >= 2 && typeof cb === "function") {
        cb(transcript);
      }
    };

    try {
      recognition.start();
    } catch {
      stopListening();
    }
  }

  function updateLanguageUI() {
    const enBtn = $("lang-en-btn");
    const hiBtn = $("lang-hi-btn");
    if (enBtn) enBtn.classList.toggle("active", currentLang === "en");
    if (hiBtn) hiBtn.classList.toggle("active", currentLang === "hi");

    const askInput = $("ask-input");
    if (askInput) {
      askInput.placeholder =
        currentLang === "hi"
          ? 'पूछें या बोलें — जैसे "NDLS से MMCT तक कल"'
          : 'Ask or speak — e.g. "Trains from Delhi to Mumbai tomorrow"';
    }
    const followInput = $("ai-followup-input");
    if (followInput) {
      followInput.placeholder =
        currentLang === "hi"
          ? "इस ट्रेन के बारे में अगला प्रश्न पूछें…"
          : "Type or speak a follow-up question…";
    }
    populateVoiceSelector();
  }

  function setLanguage(lang) {
    currentLang = lang === "hi" ? "hi" : "en";
    localStorage.setItem("railpulse-voice-lang", currentLang);
    stopSpeaking();
    updateLanguageUI();
  }

  function updateTtsToggleUI() {
    const btn = $("voice-tts-toggle");
    if (!btn) return;
    btn.classList.toggle("muted", !voiceRepliesEnabled);
    btn.setAttribute("aria-pressed", String(voiceRepliesEnabled));
    btn.title = voiceRepliesEnabled ? "Spoken replies ON (click to mute)" : "Spoken replies muted (click to enable)";
    const label = $("voice-tts-label");
    if (label) label.textContent = voiceRepliesEnabled ? "Voice On" : "Muted";
  }

  function init() {
    if (!HAS_STT) {
      document.querySelectorAll(".voice-mic-btn").forEach((btn) => {
        btn.title = "Voice input not supported in this browser (try Chrome/Edge/Safari)";
        btn.classList.add("unsupported");
      });
    }

    const mainMic = $("voice-ask-btn");
    const mainInput = $("ask-input");
    if (mainMic && mainInput) {
      mainMic.addEventListener("click", () => {
        startListening(mainMic, mainInput, (text) => {
          if (typeof window.railPulseAsk === "function") {
            window.railPulseAsk(text, { fromVoice: true });
          }
        });
      });
    }

    const followMic = $("voice-followup-btn");
    const followInput = $("ai-followup-input");
    if (followMic && followInput) {
      followMic.addEventListener("click", () => {
        startListening(followMic, followInput, (text) => {
          followInput.value = "";
          if (typeof window.railPulseAsk === "function") {
            window.railPulseAsk(text, { fromVoice: true });
          }
        });
      });
    }

    const enBtn = $("lang-en-btn");
    const hiBtn = $("lang-hi-btn");
    if (enBtn) enBtn.addEventListener("click", () => setLanguage("en"));
    if (hiBtn) hiBtn.addEventListener("click", () => setLanguage("hi"));

    const select = $("voice-select");
    if (select) {
      select.addEventListener("change", () => {
        chosenVoiceURI[currentLang] = select.value;
        localStorage.setItem(`railpulse-voice-uri-${currentLang}`, select.value);
      });
    }

    const ttsToggle = $("voice-tts-toggle");
    if (ttsToggle) {
      if (!HAS_TTS) {
        ttsToggle.classList.add("hidden");
      } else {
        updateTtsToggleUI();
        ttsToggle.addEventListener("click", () => {
          voiceRepliesEnabled = !voiceRepliesEnabled;
          localStorage.setItem("railpulse-voice-tts", voiceRepliesEnabled ? "on" : "off");
          if (!voiceRepliesEnabled) stopSpeaking();
          updateTtsToggleUI();
        });
      }
    }

    const stopBtn = $("voice-stop-btn");
    if (stopBtn) {
      stopBtn.addEventListener("click", () => {
        stopListening();
        stopSpeaking();
      });
    }

    if (HAS_TTS) {
      updateLanguageUI();
      if ("onvoiceschanged" in window.speechSynthesis) {
        window.speechSynthesis.onvoiceschanged = populateVoiceSelector;
      }
      // Retry shortly for browsers that populate neural voices asynchronously
      setTimeout(populateVoiceSelector, 400);
    } else {
      updateLanguageUI();
    }
  }

  window.RailPulseVoice = {
    speak,
    stopSpeaking,
    isVoiceEnabled: () => voiceRepliesEnabled,
    getLanguage: () => currentLang,
    setLanguage,
    supportsSpeech: HAS_STT,
  };

  document.addEventListener("DOMContentLoaded", init);
})();

/*
 * RailPulse India — Browser-Native LLM Voice Assistant (Web Speech API)
 * Zero external API keys or dependencies:
 *   - Speech-to-Text via SpeechRecognition (en-IN preferred, live interim transcript)
 *   - Auto-submits directly into Ask AI / multi-turn follow-up context on speech end
 *   - Text-to-Speech replies via speechSynthesis (Indian English voice preferred)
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

  function $(id) {
    return document.getElementById(id);
  }

  function cleanForSpeech(text) {
    return String(text || "")
      .replace(/\*\*/g, "")
      .replace(/`/g, "")
      .replace(/\s*→\s*/g, " to ")
      .replace(/\bPF\s+(\d+)/gi, "Platform $1")
      .replace(/\bIST\b/g, "I S T")
      .replace(/\s+/g, " ")
      .trim();
  }

  function pickPreferredVoice() {
    if (!HAS_TTS) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    return (
      voices.find((v) => v.lang && v.lang.toLowerCase() === "en-in") ||
      voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("en-")) ||
      voices[0] ||
      null
    );
  }

  function setSpeakingUI(speaking) {
    const stopBtn = $("voice-stop-btn");
    if (stopBtn) stopBtn.classList.toggle("hidden", !speaking);
    const pill = $("voice-status-bar");
    if (pill && !listening) {
      if (speaking) {
        pill.classList.remove("hidden");
        pill.classList.add("speaking");
        $("voice-status-text").textContent = "Speaking reply…";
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

  function speak(text) {
    if (!HAS_TTS || !voiceRepliesEnabled || !text) return;
    stopSpeaking();
    try {
      const utter = new SpeechSynthesisUtterance(cleanForSpeech(text));
      const voice = pickPreferredVoice();
      if (voice) {
        utter.voice = voice;
        utter.lang = voice.lang;
      } else {
        utter.lang = "en-IN";
      }
      utter.rate = 1.02;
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

    // Clicking the active mic again stops recording.
    if (listening && activeBtn === btn) {
      stopListening();
      return;
    }

    stopSpeaking();
    if (listening) stopListening();

    activeBtn = btn;
    activeInput = targetInput;

    recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;

    let finalText = "";

    recognition.onstart = () => {
      setListeningUI(true, "Listening… speak your train question");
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

    // Preload voices cleanly on browsers that populate them asynchronously
    if (HAS_TTS && typeof window.speechSynthesis.getVoices === "function") {
      window.speechSynthesis.getVoices();
    }
  }

  window.RailPulseVoice = {
    speak,
    stopSpeaking,
    isVoiceEnabled: () => voiceRepliesEnabled,
    supportsSpeech: HAS_STT,
  };

  document.addEventListener("DOMContentLoaded", init);
})();

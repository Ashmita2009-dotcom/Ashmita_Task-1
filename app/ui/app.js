// Aurora AI Frontend Controller

document.addEventListener("DOMContentLoaded", () => {
    // --- WebSocket Setup ---
    let ws;
    const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${wsProtocol}//${window.location.host}/ws`;
    
    // --- DOM Elements ---
    const micBtn = document.getElementById("mic-trigger");
    const micIcon = document.getElementById("mic-icon");
    const statusText = document.getElementById("status-text");
    const statusGlow = document.getElementById("status-glow");
    const chatThread = document.getElementById("chat-thread");
    const textForm = document.getElementById("text-input-form");
    const textInput = document.getElementById("text-input");
    
    // Modals
    const modals = {
        commands: document.getElementById("modal-commands"),
        reminders: document.getElementById("modal-reminders"),
        logs: document.getElementById("modal-logs"),
        settings: document.getElementById("modal-settings")
    };
    
    // Modal Toggles
    const btnCommands = document.getElementById("btn-commands");
    const btnReminders = document.getElementById("btn-reminders");
    const btnLogs = document.getElementById("btn-logs");
    const btnSettings = document.getElementById("btn-settings");
    
    // Alarm Overlay
    const alarmOverlay = document.getElementById("alarm-overlay");
    const alarmText = document.getElementById("alarm-text");
    const btnAlarmDismiss = document.getElementById("btn-alarm-dismiss");
    
    // Settings ranges
    const setSpeedRange = document.getElementById("set-speed");
    const speedValLabel = document.getElementById("speed-val");
    const setVolRange = document.getElementById("set-volume");
    const volumeValLabel = document.getElementById("volume-val");
    
    let currentState = "idle";
    let alarmInterval = null;

    // --- Browser-side Speech Recognition Setup ---
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    let recognition = null;
    let isWebSpeechSupported = false;
    
    if (SpeechRecognition) {
        isWebSpeechSupported = true;
        recognition = new SpeechRecognition();
        recognition.continuous = false;
        recognition.interimResults = false;
        recognition.lang = 'en-US';
        
        recognition.onstart = () => {
            updateStatus("listening");
        };
        
        recognition.onresult = (event) => {
            const resultIndex = event.resultIndex ?? 0;
            const transcript = Array.from(event.results)
                .slice(resultIndex)
                .map(result => result[0].transcript)
                .join(" ")
                .trim();
            if (transcript) {
                ws.send(JSON.stringify({
                    action: "text_command",
                    text: transcript
                }));
            }
        };
        
        recognition.onerror = (e) => {
            console.error("Browser Speech recognition error:", e.error);
            updateStatus("idle");
            if (e.error === "not-allowed" || e.error === "service-not-allowed" || e.error === "audio-capture") {
                alert("Microphone access was denied or unavailable. Falling back to the server microphone listener.");
                ws.send(JSON.stringify({ action: "listen" }));
            }
        };
        
        recognition.onend = () => {
            if (currentState === "listening") {
                updateStatus("idle");
            }
        };
    }

    // --- Browser-side Text-To-Speech Synthesis ---
    function speakInBrowser(text) {
        if (!('speechSynthesis' in window)) return;
        
        // Cancel active synthesis speech
        window.speechSynthesis.cancel();
        
        const utterance = new SpeechSynthesisUtterance(text);
        
        // Load rate & volume settings from UI ranges
        const speed = parseInt(setSpeedRange.value) || 175;
        const volume = parseFloat(setVolRange.value) || 1.0;
        
        // Normalize speed: 175 wpm is 1.0 rate
        utterance.rate = speed / 175;
        utterance.volume = volume;
        
        // Selected voice
        const voiceSelect = document.getElementById("set-voice");
        const voiceId = voiceSelect ? voiceSelect.value : "";
        if (voiceId) {
            const voices = window.speechSynthesis.getVoices();
            const selectedVoice = voices.find(v => v.voiceURI === voiceId || v.name === voiceId);
            if (selectedVoice) {
                utterance.voice = selectedVoice;
            }
        }
        
        utterance.onstart = () => {
            updateStatus("speaking");
        };
        
        utterance.onend = () => {
            if (currentState === "speaking") {
                updateStatus("idle");
            }
        };
        
        utterance.onerror = () => {
            if (currentState === "speaking") {
                updateStatus("idle");
            }
        };
        
        window.speechSynthesis.speak(utterance);
    }

    // Pre-populate browser voices when loaded
    if ('speechSynthesis' in window) {
        const loadBrowserVoices = () => {
            const voiceSelect = document.getElementById("set-voice");
            if (voiceSelect && voiceSelect.options.length <= 1) {
                const voices = window.speechSynthesis.getVoices();
                voices.forEach(voice => {
                    const opt = document.createElement("option");
                    opt.value = voice.voiceURI;
                    opt.innerText = `${voice.name} (${voice.lang})`;
                    voiceSelect.appendChild(opt);
                });
            }
        };
        if (window.speechSynthesis.onvoiceschanged !== undefined) {
            window.speechSynthesis.onvoiceschanged = loadBrowserVoices;
        }
        loadBrowserVoices();
    }

    // Connect WebSocket
    function connectWS() {
        ws = new WebSocket(wsUrl);
        
        ws.onopen = () => {
            console.log("WebSocket connection established.");
            updateStatus("idle");
        };
        
        ws.onmessage = (event) => {
            try {
                const message = jsonParseSafe(event.data);
                if (!message) return;
                
                const { event: evType, state, role, text, data } = message;
                
                if (evType === "state_change") {
                    if (state !== "speaking" || !window.speechSynthesis.speaking) {
                        updateStatus(state);
                    }
                } else if (evType === "transcript") {
                    appendMessage(role, text);
                    if (role === "assistant") {
                        speakInBrowser(text);
                    }
                } else if (evType === "reminder_trigger") {
                    triggerAlarm(data);
                }
            } catch (e) {
                console.error("Error processing websocket payload:", e);
            }
        };
        
        ws.onclose = () => {
            console.log("WebSocket disconnected. Reconnecting in 3s...");
            statusText.innerText = "Reconnecting...";
            statusGlow.className = "status-dot-thinking";
            setTimeout(connectWS, 3000);
        };
        
        ws.onerror = (err) => {
            console.error("WebSocket encountered error: ", err);
        };
    }
    
    connectWS();
    
    // --- Helper functions ---
    function jsonParseSafe(str) {
        try { return JSON.parse(str); }
        catch (e) { return null; }
    }
    
    // Update Assistant visual status state
    function updateStatus(state) {
        currentState = state;
        
        // Reset classes
        micBtn.className = "mic-btn";
        
        if (state === "idle") {
            statusText.innerText = "Ready";
            statusGlow.className = "status-dot-idle";
            micBtn.classList.add("status-idle");
        } else if (state === "listening") {
            statusText.innerText = "Listening...";
            statusGlow.className = "status-dot-listening";
            micBtn.classList.add("status-listening");
        } else if (state === "thinking") {
            statusText.innerText = "Thinking...";
            statusGlow.className = "status-dot-thinking";
            micBtn.classList.add("status-thinking");
        } else if (state === "speaking") {
            statusText.innerText = "Speaking...";
            statusGlow.className = "status-dot-speaking";
            micBtn.classList.add("status-speaking");
        } else if (state.startsWith("error")) {
            if (state === "error_no_mic") {
                statusText.innerText = "Microphone Missing";
            } else {
                statusText.innerText = "Microphone Error";
            }
            statusGlow.className = "status-dot-listening"; // Red dot
            micBtn.classList.add("status-thinking");
        }
    }
    
    // Append conversation transcripts
    function appendMessage(role, text) {
        // If query is blank prompt, skip appending it to bubble logs
        if (!text || text === "Yes? I'm listening.") return;
        
        // Remove typing indicators if any
        removeTypingIndicators();
        
        const messageDiv = document.createElement("div");
        messageDiv.classList.add("message", `${role}-message`);
        
        const contentDiv = document.createElement("div");
        contentDiv.classList.add("msg-content");
        contentDiv.innerText = text;
        
        messageDiv.appendChild(contentDiv);
        chatThread.appendChild(messageDiv);
        
        // Scroll to view
        chatThread.scrollTop = chatThread.scrollHeight;
    }
    
    function removeTypingIndicators() {
        const indicators = document.querySelectorAll(".typing-indicator");
        indicators.forEach(el => el.remove());
    }

    // --- Interactive microphone clicks ---
    micBtn.addEventListener("click", () => {
        if (currentState === "speaking") {
            // Interrupt speech
            if ('speechSynthesis' in window) {
                window.speechSynthesis.cancel();
            }
            ws.send(JSON.stringify({ action: "stop_speak" }));
        } else if (currentState === "listening") {
            if (isWebSpeechSupported && recognition) {
                recognition.stop();
            }
        } else {
            if (isWebSpeechSupported && recognition) {
                try {
                    recognition.start();
                } catch (e) {
                    console.error("Failed to start browser recognition:", e);
                    ws.send(JSON.stringify({ action: "listen" }));
                }
            } else {
                if (currentState.startsWith("error")) {
                    alert("No microphone input source was detected. Please check permissions or type commands in the text bar.");
                } else {
                    // Trigger active server speech recognition
                    ws.send(JSON.stringify({ action: "listen" }));
                }
            }
        }
    });

    // --- Text Command Submission ---
    textForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const text = textInput.value.trim();
        if (!text) return;
        
        // Clear input field
        textInput.value = "";
        
        // Send command to server
        ws.send(JSON.stringify({
            action: "text_command",
            text: text
        }));
    });

    // --- Browser synthesized Web Audio chimes ---
    function playChime() {
        try {
            const AudioContext = window.AudioContext || window.webkitAudioContext;
            const audioCtx = new AudioContext();
            
            const now = audioCtx.currentTime;
            const playNote = (freq, startTime, duration) => {
                const osc = audioCtx.createOscillator();
                const gain = audioCtx.createGain();
                
                osc.type = "sine";
                osc.frequency.setValueAtTime(freq, startTime);
                
                // Exponential roll-off sound
                gain.gain.setValueAtTime(0.25, startTime);
                gain.gain.exponentialRampToValueAtTime(0.001, startTime + duration);
                
                osc.connect(gain);
                gain.connect(audioCtx.destination);
                
                osc.start(startTime);
                osc.stop(startTime + duration);
            };
            
            // Beautiful arpeggio (C5 -> E5 -> G5)
            playNote(523.25, now, 0.8);
            playNote(659.25, now + 0.15, 0.8);
            playNote(783.99, now + 0.3, 1.0);
        } catch (e) {
            console.error("Web Audio API not supported or blocked:", e);
        }
    }
    
    // --- Alarm alerts for Reminders ---
    function triggerAlarm(data) {
        alarmText.innerText = data.missed 
            ? `Missed Reminder: "${data.text}"` 
            : `Time to: "${data.text}"`;
            
        alarmOverlay.style.display = "flex";
        
        // Play sound sequence immediately and repeat
        playChime();
        alarmInterval = setInterval(playChime, 3000);
    }
    
    btnAlarmDismiss.addEventListener("click", () => {
        alarmOverlay.style.display = "none";
        if (alarmInterval) {
            clearInterval(alarmInterval);
            alarmInterval = null;
        }
    });

    // --- Modal toggles ---
    function openModal(modalName) {
        // Hide all modals
        Object.values(modals).forEach(m => m.style.display = "none");
        
        const targetModal = modals[modalName];
        if (targetModal) {
            targetModal.style.display = "flex";
            // Fetch relevant data on open
            if (modalName === "settings") loadSettings();
            else if (modalName === "commands") loadCustomCommands();
            else if (modalName === "reminders") loadReminders();
            else if (modalName === "logs") loadLogs();
        }
    }
    
    btnCommands.addEventListener("click", () => openModal("commands"));
    btnReminders.addEventListener("click", () => openModal("reminders"));
    btnLogs.addEventListener("click", () => openModal("logs"));
    btnSettings.addEventListener("click", () => openModal("settings"));
    
    // Close modals on clicking X or clicking outside the card
    document.querySelectorAll(".close-modal").forEach(btn => {
        btn.addEventListener("click", () => {
            btn.closest(".modal").style.display = "none";
        });
    });
    
    window.addEventListener("click", (e) => {
        if (e.target.classList.contains("modal")) {
            e.target.style.display = "none";
            if (e.target === alarmOverlay && alarmInterval) {
                // Dismiss alarm if clicking outside
                clearInterval(alarmInterval);
                alarmInterval = null;
            }
        }
    });

    // --- Slider UI update helpers ---
    setSpeedRange.addEventListener("input", (e) => {
        speedValLabel.innerText = `${e.target.value} wpm`;
    });
    setVolRange.addEventListener("input", (e) => {
        volumeValLabel.innerText = `${Math.round(e.target.value * 100)}%`;
    });

    // --- REST Fetch Handlers ---

    // Fetch and populate Settings
    function loadSettings() {
        fetch("/api/settings")
            .then(res => res.json())
            .then(data => {
                setSpeedRange.value = data.voice_speed;
                speedValLabel.innerText = `${data.voice_speed} wpm`;
                
                setVolRange.value = data.voice_volume;
                volumeValLabel.innerText = `${Math.round(data.voice_volume * 100)}%`;
                
                document.getElementById("set-location").value = data.default_location || "";
                document.getElementById("set-smtp-server").value = data.smtp_server || "";
                document.getElementById("set-smtp-port").value = data.smtp_port || 587;
                document.getElementById("set-smtp-email").value = data.smtp_email || "";
                document.getElementById("set-weather-key").value = data.openweathermap_api_key || "";
                document.getElementById("set-ai-provider").value = data.ai_provider || "none";
                document.getElementById("set-ai-model").value = data.ai_model || "";
                document.getElementById("set-ai-url").value = data.ai_api_url || "";
                document.getElementById("set-ai-key").value = data.ai_api_key || "";
                
                // Populate voice engine select list using browser voices
                const voiceSelect = document.getElementById("set-voice");
                voiceSelect.innerHTML = '<option value="">Default OS Accent</option>';
                if ('speechSynthesis' in window) {
                    const voices = window.speechSynthesis.getVoices();
                    voices.forEach(voice => {
                        const opt = document.createElement("option");
                        opt.value = voice.voiceURI;
                        opt.innerText = `${voice.name} (${voice.lang})`;
                        if (voice.voiceURI === data.voice_id || voice.name === data.voice_id) {
                            opt.selected = true;
                        }
                        voiceSelect.appendChild(opt);
                    });
                }
            })
            .catch(err => console.error("Error loading settings:", err));
    }
    
    // Save Settings
    document.getElementById("settings-form").addEventListener("submit", (e) => {
        e.preventDefault();
        
        const payload = {
            voice_speed: parseInt(setSpeedRange.value),
            voice_volume: parseFloat(setVolRange.value),
            voice_id: document.getElementById("set-voice").value,
            default_location: document.getElementById("set-location").value,
            smtp_server: document.getElementById("set-smtp-server").value,
            smtp_port: parseInt(document.getElementById("set-smtp-port").value),
            smtp_email: document.getElementById("set-smtp-email").value,
            smtp_password: document.getElementById("set-smtp-pass").value || null, // only send if filled
            openweathermap_api_key: document.getElementById("set-weather-key").value || null,
            ai_provider: document.getElementById("set-ai-provider").value,
            ai_model: document.getElementById("set-ai-model").value,
            ai_api_url: document.getElementById("set-ai-url").value,
            ai_api_key: document.getElementById("set-ai-key").value || null
        };
        
        fetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === "success") {
                modals.settings.style.display = "none";
                alert("Settings saved successfully!");
            }
        })
        .catch(err => alert("Failed to save settings: " + err));
    });

    // Fetch Custom Commands
    function loadCustomCommands() {
        const listEl = document.getElementById("commands-list");
        listEl.innerHTML = '<li class="item-subtitle">Loading commands...</li>';
        
        fetch("/api/commands")
            .then(res => res.json())
            .then(data => {
                listEl.innerHTML = "";
                if (data.length === 0) {
                    listEl.innerHTML = '<li class="item-subtitle">No custom commands created yet.</li>';
                    return;
                }
                
                data.forEach(cmd => {
                    const li = document.createElement("li");
                    
                    const info = document.createElement("div");
                    info.classList.add("item-info");
                    
                    const title = document.createElement("span");
                    title.classList.add("item-title");
                    title.innerText = cmd.trigger_phrase;
                    
                    const subtitle = document.createElement("span");
                    subtitle.classList.add("item-subtitle");
                    
                    let actName = "Action";
                    if (cmd.action_type === "open_url") actName = "Open URL";
                    else if (cmd.action_type === "play_music") actName = "Play Music";
                    else if (cmd.action_type === "system_volume") actName = "Set Volume";
                    subtitle.innerText = `${actName}: ${cmd.action_value}`;
                    
                    info.appendChild(title);
                    info.appendChild(subtitle);
                    
                    const delBtn = document.createElement("button");
                    delBtn.classList.add("btn-delete");
                    delBtn.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/></svg>';
                    
                    delBtn.addEventListener("click", () => {
                        if (confirm(`Delete command: "${cmd.trigger_phrase}"?`)) {
                            fetch(`/api/commands/${encodeURIComponent(cmd.trigger_phrase)}`, { method: "DELETE" })
                                .then(res => res.json())
                                .then(() => loadCustomCommands())
                                .catch(err => console.error(err));
                        }
                    });
                    
                    li.appendChild(info);
                    li.appendChild(delBtn);
                    listEl.appendChild(li);
                });
            })
            .catch(err => console.error("Error loading commands:", err));
    }
    
    // Add Custom Command
    document.getElementById("command-form").addEventListener("submit", (e) => {
        e.preventDefault();
        
        const phrase = document.getElementById("cmd-phrase").value.trim();
        const type = document.getElementById("cmd-type").value;
        const val = document.getElementById("cmd-value").value.trim();
        
        if (!phrase || !val) return;
        
        fetch("/api/commands", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                trigger_phrase: phrase,
                action_type: type,
                action_value: val
            })
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === "success") {
                document.getElementById("cmd-phrase").value = "";
                document.getElementById("cmd-value").value = "";
                loadCustomCommands();
            }
        })
        .catch(err => console.error(err));
    });

    // Fetch Pending Reminders
    function loadReminders() {
        const listEl = document.getElementById("reminders-list");
        listEl.innerHTML = '<li class="item-subtitle">Loading reminders...</li>';
        
        fetch("/api/reminders")
            .then(res => res.json())
            .then(data => {
                listEl.innerHTML = "";
                if (data.length === 0) {
                    listEl.innerHTML = '<li class="item-subtitle">No active reminders.</li>';
                    return;
                }
                
                data.forEach(rem => {
                    const li = document.createElement("li");
                    
                    const info = document.createElement("div");
                    info.classList.add("item-info");
                    
                    const title = document.createElement("span");
                    title.classList.add("item-title");
                    title.innerText = rem.text;
                    
                    const subtitle = document.createElement("span");
                    subtitle.classList.add("item-subtitle");
                    
                    // Format trigger time nicely
                    const tDate = new Date(rem.trigger_time);
                    subtitle.innerText = `Alerts at: ${tDate.toLocaleTimeString()}`;
                    
                    info.appendChild(title);
                    info.appendChild(subtitle);
                    
                    const delBtn = document.createElement("button");
                    delBtn.classList.add("btn-delete");
                    delBtn.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';
                    
                    delBtn.addEventListener("click", () => {
                        fetch(`/api/reminders/${rem.id}`, { method: "DELETE" })
                            .then(res => res.json())
                            .then(() => loadReminders())
                            .catch(err => console.error(err));
                    });
                    
                    li.appendChild(info);
                    li.appendChild(delBtn);
                    listEl.appendChild(li);
                });
            })
            .catch(err => console.error("Error loading reminders:", err));
    }

    // Fetch Execution logs
    function loadLogs() {
        const logViewer = document.getElementById("log-viewer");
        logViewer.innerHTML = "Fetching database log records...";
        
        fetch("/api/logs?limit=70")
            .then(res => res.json())
            .then(data => {
                logViewer.innerHTML = "";
                if (data.length === 0) {
                    logViewer.innerText = "No system logs in database yet.";
                    return;
                }
                
                data.forEach(log => {
                    const entry = document.createElement("div");
                    entry.classList.add("log-entry");
                    
                    const timeSpan = document.createElement("span");
                    timeSpan.classList.add("log-time");
                    timeSpan.innerText = `[${log.timestamp}] `;
                    
                    const levelSpan = document.createElement("span");
                    levelSpan.classList.add("log-level", log.level);
                    levelSpan.innerText = `${log.level} `;
                    
                    const catSpan = document.createElement("span");
                    catSpan.classList.add("log-cat");
                    catSpan.innerText = `(${log.category}): `;
                    
                    const msgText = document.createTextNode(log.message);
                    
                    entry.appendChild(timeSpan);
                    entry.appendChild(levelSpan);
                    entry.appendChild(catSpan);
                    entry.appendChild(msgText);
                    
                    logViewer.appendChild(entry);
                });
                
                // Scroll logs to top/bottom
                logViewer.scrollTop = logViewer.scrollHeight;
            })
            .catch(err => logViewer.innerText = "Failed to load logs: " + err);
    }
});

const BASE_URL = "http://localhost:8000";


// ============================
// UI: Add message to chat
// ============================
function addMessage(text, role = "bot") {
    const chatBox = document.getElementById("chatBox");

    const msg = document.createElement("div");
    msg.className = role === "user" ? "msg user" : "msg bot";
    msg.innerText = text;

    chatBox.appendChild(msg);
    chatBox.scrollTop = chatBox.scrollHeight;
}


// ============================
// Send chat message
// ============================
async function sendChat() {
    const input = document.getElementById("chatInput");
    const text = input.value.trim();

    if (!text) return;

    addMessage(text, "user");
    input.value = "";

    addMessage("⏳ Processing...", "bot");

    try {
        const result = await processAI(text);

        // remove "processing..."
        removeLastBotMessage();

        handleAIResponse(result);

    } catch (err) {
        console.error(err);
        removeLastBotMessage();
        addMessage("⚠️ Error processing request", "bot");
    }
}


// ============================
// Call backend AI (Gemini via FastAPI OR direct API later)
// ============================
async function processAI(text) {
    const res = await fetch(`${BASE_URL}/ai/process`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({ text })
    });

    if (!res.ok) {
        throw new Error("AI request failed");
    }

    return await res.json();
}


// ============================
// Handle structured AI response
// ============================
function handleAIResponse(response) {
    if (!response || !response.type) {
        addMessage("⚠️ Invalid response from AI", "bot");
        return;
    }

    if (response.type === "patient") {
        addMessage("🧑‍⚕️ Patient registered successfully", "bot");
        addMessage(`Name: ${response.data.first_name} ${response.data.last_name}`, "bot");
    }

    if (response.type === "prescription") {
        addMessage("💊 Prescription created successfully", "bot");
        addMessage(`Drug: ${response.data.drug}`, "bot");
    }
}


// ============================
// Remove last bot message (loading text)
// ============================
function removeLastBotMessage() {
    const chatBox = document.getElementById("chatBox");
    const msgs = chatBox.getElementsByClassName("msg bot");

    if (msgs.length > 0) {
        chatBox.removeChild(msgs[msgs.length - 1]);
    }
}


// ============================
// Enter key support
// ============================
document.addEventListener("DOMContentLoaded", () => {
    const input = document.getElementById("chatInput");

    input.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
            sendChat();
        }
    });
});
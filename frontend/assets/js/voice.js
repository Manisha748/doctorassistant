const BASE_URL = "http://localhost:8000";


// ==========================
// UI helper
// ==========================
function addMessage(text, type) {
    const div = document.createElement("div");
    div.className = "msg " + type;
    div.innerText = text;
    document.getElementById("chatBox").appendChild(div);
}


// ==========================
// Send chat message
// ==========================
async function sendMessage() {
    const input = document.getElementById("textInput");
    const text = input.value.trim();

    if (!text) return;

    addMessage("🧑‍⚕️ " + text, "user");
    input.value = "";

    document.getElementById("status").innerText = "Processing...";

    await processAI(text);

    document.getElementById("status").innerText = "Ready";
}


// ==========================
// CORE AI PROCESSOR (Gemini Flash)
// ==========================
async function processAI(text) {
    try {
        const geminiResponse = await callGemini(text);

        const cleaned = extractJSON(geminiResponse);

        const parsed = JSON.parse(cleaned);

        if (parsed.type === "patient") {
            await createPatient(parsed.data);
            addMessage("✅ Patient saved successfully", "bot");
        }

        if (parsed.type === "prescription") {
            await createPrescription(parsed.data);
            addMessage("💊 Prescription saved successfully", "bot");
        }

    } catch (err) {
        console.error(err);
        addMessage("⚠️ Failed to process request", "bot");
    }
}


// ==========================
// Gemini Flash API call
// ==========================
async function callGemini(text) {
    const res = await fetch(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key=YOUR_API_KEY",
        {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                contents: [{
                    parts: [{
                        text: `
You are a medical assistant.

Convert input into STRICT JSON ONLY:

If patient:
{
"type":"patient",
"data":{
"first_name":"",
"last_name":"",
"dob":"",
"age":"",
"gender":"",
"mobile":"",
"address":""
}
}

If prescription:
{
"type":"prescription",
"data":{
"drug":"",
"drug_type":"",
"dosage":"",
"duration":"",
"method":"",
"quantity":"",
"unit":""
}
}

Input:
${text}
                        `
                    }]
                }]
            })
        }
    );

    const data = await res.json();

    return data.candidates[0].content.parts[0].text;
}


// ==========================
// Extract JSON safely
// ==========================
function extractJSON(text) {
    const start = text.indexOf("{");
    const end = text.lastIndexOf("}");
    return text.substring(start, end + 1);
}


// ==========================
// Backend API calls
// ==========================
async function createPatient(data) {
    return await fetch(`${BASE_URL}/patients/`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    });
}

async function createPrescription(data) {
    return await fetch(`${BASE_URL}/prescriptions/`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    });
}
const BASE_URL = "http://localhost:8000";

async function postJSON(url, data) {
    const res = await fetch(BASE_URL + url, {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    });

    return await res.json();
}

// voice → whisper backend
async function uploadVoice(file) {
    const form = new FormData();
    form.append("file", file);

    const res = await fetch(BASE_URL + "/voice/transcribe", {
        method: "POST",
        body: form
    });

    return await res.json();
}

// gemini call
async function callGemini(text) {
    const res = await fetch("https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key=YOUR_API_KEY", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            contents: [{
                parts: [{
                    text: `
Convert into JSON ONLY:

If patient:
{
"type":"patient",
"data":{
"first_name":"",
"last_name":"",
"age":"",
"gender":"",
"mobile":""
}
}

If prescription:
{
"type":"prescription",
"data":{
"drug":"",
"dosage":"",
"duration":"",
"quantity":""
}
}

Input: ${text}
                    `
                }]
            }]
        })
    });

    const data = await res.json();
    return data.candidates[0].content.parts[0].text;
}
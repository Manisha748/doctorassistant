const CONFIG = {
    BASE_URL: "http://localhost:8000"
};

async function apiRequest(endpoint, method = "GET", body = null, requiresAuth = false) {
    const options = {
        method,
        headers: {
            "Content-Type": "application/json"
        }
    };

    if (requiresAuth) {
        const token = localStorage.getItem("token");
        if (!token) {
            throw new Error("No authentication token found");
        }
        options.headers["Authorization"] = `Bearer ${token}`;
    }

    if (body) {
        options.body = JSON.stringify(body);
    }

    const response = await fetch(CONFIG.BASE_URL + endpoint, options);
    
    if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || "API request failed");
    }
    
    return await response.json();
}

function setToken(token) {
    localStorage.setItem("token", token);
}

function getToken() {
    return localStorage.getItem("token");
}

function clearToken() {
    localStorage.removeItem("token");
}
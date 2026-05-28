async function signup() {
    const userData = {
        email: document.getElementById("s_email").value,
        password: document.getElementById("s_password").value,
        first_name: document.getElementById("s_first_name").value,
        last_name: document.getElementById("s_last_name").value,
        registration_number: document.getElementById("s_registration_number")?.value || "",
        mobile_number: document.getElementById("s_mobile")?.value || "",
        address1: document.getElementById("s_address1")?.value || "",
        address2: document.getElementById("s_address2")?.value || "",
        city: document.getElementById("s_city")?.value || "",
        qualification: document.getElementById("s_qualification")?.value || "",
        department: document.getElementById("s_department")?.value || "",
        role: document.getElementById("s_role")?.value || "doctor"
    };
    
    try {
        const data = await apiRequest("/auth/signup", "POST", userData);
        alert(data.message || "Signup successful!");
        window.location.href = "index.html";
    } catch (error) {
        alert("Signup failed: " + error.message);
    }
}

async function login() {
    const email = document.getElementById("email").value;
    const password = document.getElementById("password").value;
    
    try {
        const data = await apiRequest("/auth/login", "POST", { email, password });
        if (data.access_token) {
            setToken(data.access_token);
            alert("Login success");
            window.location.href = "dashboard.html";
        }
    } catch (error) {
        alert("Login failed: " + error.message);
    }
}

function logout() {
    clearToken();
    window.location.href = "index.html";
}
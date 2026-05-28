async function createPatient() {
    const data = await apiRequest("/patients/", "POST", {
        first_name: first_name.value,
        last_name: last_name.value,
        age: age.value,
        gender: gender.value,
        mobile_number: mobile.value,
        dob: dob.value,
        address: address.value,
        city: city.value
    });

    alert("Patient created: " + data.patient_id);
}
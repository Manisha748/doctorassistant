async function createPrescription() {
    const data = await apiRequest("/prescriptions/", "POST", {
        patient_id: patient_id.value,
        drug: drug.value,
        drug_type: drug_type.value,
        dosage: dosage.value,
        duration: duration.value,
        method: method.value,
        quantity: quantity.value,
        unit: unit.value,
        notes: notes.value
    });

    alert("Prescription created: " + data.prescription_id);
}
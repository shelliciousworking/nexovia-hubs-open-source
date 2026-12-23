const grade = document.getElementById('review-grade');
function calculateGrade() {
    let count = 0, sum = 0, complete = true;
    for (const area of grade.form.querySelectorAll('.grade-area')) {
        const active = area.querySelector('input').checked;
        area.querySelector('.grade-fields').hidden = !active;
        for (const input of area.querySelectorAll('input[type=number]')) {
            input.disabled = !active;
            input.required = active;
            if (!active) continue;
            complete &&= input.validity.valid;
            sum += Math.round(input.valueAsNumber * 10);
            count++;
        }
    }
    const value = !count ? 'Choose an area' : complete ? (Math.round(sum / count) / 10).toFixed(1)+' / 5' : 'Complete the ratings';
    if (grade.value !== value) grade.value = value;
}
grade.form.addEventListener('input', calculateGrade);
window.addEventListener('pageshow', calculateGrade);
calculateGrade();

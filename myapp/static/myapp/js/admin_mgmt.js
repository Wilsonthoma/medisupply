document.addEventListener("DOMContentLoaded", () => {
    const sectionHeadings = document.querySelectorAll("h2.h6");
    sectionHeadings.forEach((heading) => {
        heading.classList.add("ms-admin-section-title");
    });

    const tableCells = document.querySelectorAll("tbody tr td");
    tableCells.forEach((cell) => {
        const text = cell.textContent.trim();
        if (text === "Active" || text === "Inactive") {
            cell.classList.add("fw-semibold");
            cell.classList.add(text === "Active" ? "text-success" : "text-muted");
        }
    });

    const modalEl = document.getElementById("resetPasswordModal");
    const resetForm = document.getElementById("resetPasswordForm");
    const userIdInput = document.getElementById("resetUserIdInput");
    const targetUsernameEl = document.getElementById("resetTargetUsername");
    const newPasswordInput = document.getElementById("id_new_password");
    const confirmPasswordInput = document.getElementById("id_confirm_password");

    if (modalEl) {
        modalEl.addEventListener("show.bs.modal", (event) => {
            const button = event.relatedTarget;
            if (!button) return;

            if (userIdInput) {
                userIdInput.value = button.getAttribute("data-user-id") || "";
            }
            if (targetUsernameEl) {
                targetUsernameEl.textContent = button.getAttribute("data-username") || "";
            }
            [newPasswordInput, confirmPasswordInput].forEach((input) => {
                if (!input) return;
                input.value = "";
                input.classList.remove("is-invalid");
            });
        });
    }

    if (resetForm && newPasswordInput && confirmPasswordInput) {
        resetForm.addEventListener("submit", (event) => {
            const pw = newPasswordInput.value;
            const confirmPw = confirmPasswordInput.value;
            const pwEmpty = !pw.trim();
            const mismatch = pw !== confirmPw || !confirmPw.trim();

            newPasswordInput.classList.toggle("is-invalid", pwEmpty);
            confirmPasswordInput.classList.toggle("is-invalid", mismatch);

            if (pwEmpty || mismatch) {
                event.preventDefault();
            }
        });
    }
});
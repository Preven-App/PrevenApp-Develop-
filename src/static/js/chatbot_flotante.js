document.addEventListener("DOMContentLoaded", () => {
    const widget = document.getElementById("ai-chat-widget");
    const toggleBtn = document.getElementById("ai-fab-btn");
    const closeBtn = document.getElementById("ai-close-btn");
    const form = document.getElementById("ai-chat-form");
    const input = document.getElementById("ai-chat-input");
    const messagesBox = document.getElementById("ai-chat-messages");

    if (!widget || !toggleBtn || !form || !input || !messagesBox) return;

    function getCookie(name) {
        let cookieValue = null;
        if (document.cookie && document.cookie !== "") {
            const cookies = document.cookie.split(";");
            for (let i = 0; i < cookies.length; i++) {
                const cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + "=")) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }

    function appendMessage(text, sender) {
        const div = document.createElement("div");
        div.className = `ai-msg ${sender}`;
        div.textContent = text;
        messagesBox.appendChild(div);
        messagesBox.scrollTop = messagesBox.scrollHeight;
        return div;
    }

    toggleBtn.addEventListener("click", () => {
        widget.classList.toggle("open");
        if (widget.classList.contains("open")) {
            input.focus();
        }
    });

    if (closeBtn) {
        closeBtn.addEventListener("click", () => {
            widget.classList.remove("open");
        });
    }

    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const texto = input.value.trim();
        if (!texto) return;

        appendMessage(texto, "user");
        input.value = "";
        input.disabled = true;

        const typingMsg = appendMessage("Pensando...", "bot");
        const endpoint = form.dataset.endpoint;

        try {
            const response = await fetch(endpoint, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCookie("csrftoken"),
                },
                body: JSON.stringify({ mensaje: texto }),
            });

            const data = await response.json();
            typingMsg.remove();

            if (!response.ok) {
                appendMessage(data.error || "Ocurrió un error al responder.", "bot");
            } else {
                appendMessage(data.respuesta, "bot");
            }
        } catch (err) {
            typingMsg.remove();
            appendMessage("No pude conectarme con el asistente en este momento.", "bot");
        } finally {
            input.disabled = false;
            input.focus();
        }
    });
});
(function () {
    const createButton = document.getElementById('toggle-create-room');
    const createForm = document.getElementById('modal-crear-sala');
    if (createButton && createForm) {
        createButton.addEventListener('click', function () {
            createForm.hidden = !createForm.hidden;
            createButton.setAttribute('aria-expanded', String(!createForm.hidden));
        });
    }

    const fileInput = document.getElementById('chat-attachment');
    const chooseAttachment = document.getElementById('choose-attachment');
    const preview = document.getElementById('attachment-preview');
    let previewUrl = null;
    if (fileInput && chooseAttachment && preview) {
        chooseAttachment.addEventListener('click', function () {
            fileInput.click();
        });
        fileInput.addEventListener('change', function () {
            preview.replaceChildren();
            preview.hidden = true;
            if (previewUrl) {
                URL.revokeObjectURL(previewUrl);
                previewUrl = null;
            }
            const file = fileInput.files[0];
            if (!file) return;
            const allowed = /\.(pdf|jpe?g|png|webp)$/i.test(file.name);
            if (!allowed || file.size > 5 * 1024 * 1024) {
                fileInput.setCustomValidity('Adjunta un PDF o imagen de hasta 5 MB.');
                fileInput.reportValidity();
                fileInput.setCustomValidity('');
                fileInput.value = '';
                return;
            }
            fileInput.setCustomValidity('');
            preview.hidden = false;
            const name = document.createElement('span');
            name.textContent = file.name;
            preview.appendChild(name);
            if (file.type.startsWith('image/')) {
                previewUrl = URL.createObjectURL(file);
                const image = document.createElement('img');
                image.src = previewUrl;
                image.alt = 'Vista previa del archivo adjunto';
                preview.appendChild(image);
            }
        });
    }

    const messageForm = document.getElementById('chat-message-form');
    if (messageForm) {
        messageForm.addEventListener('submit', function (event) {
            const content = messageForm.querySelector('input[name="contenido"]').value.trim();
            const file = fileInput && fileInput.files[0];
            if (!content && !file) {
                event.preventDefault();
                messageForm.querySelector('input[name="contenido"]').setCustomValidity(
                    'Escribe un mensaje o selecciona un archivo.'
                );
                messageForm.querySelector('input[name="contenido"]').reportValidity();
            }
        });
        const messageInput = messageForm.querySelector('input[name="contenido"]');
        messageInput.addEventListener('input', function () {
            messageInput.setCustomValidity('');
        });
    }

    const messageList = document.getElementById('chat-mensajes');
    if (!messageList || !messageList.dataset.pollUrl) return;

    const currentUserId = messageList.dataset.currentUser;
    let lastMessageId = Number(messageList.dataset.lastId || 0);
    messageList.scrollTop = messageList.scrollHeight;

    function appendMessage(message) {
        if (messageList.querySelector('[data-message-id="' + message.id + '"]')) return;
        const emptyState = document.getElementById('empty-chat');
        if (emptyState) emptyState.remove();

        const own = String(message.autor_id) === currentUserId;
        const professional = message.rol === 'Profesional';
        const row = document.createElement('article');
        row.className = 'message-row ' + (own ? 'message-own' : 'message-other') +
            (professional ? ' is-pro' : ' is-user');
        row.dataset.messageId = String(message.id);

        const avatar = document.createElement('div');
        avatar.className = 'msg-avatar';
        const icon = document.createElement('i');
        icon.className = 'fa-solid ' + (professional ? 'fa-user-doctor' : 'fa-user');
        avatar.appendChild(icon);

        const content = document.createElement('div');
        content.className = 'message-content';
        const author = document.createElement('div');
        author.className = 'msg-author';
        const name = document.createElement('span');
        name.textContent = own ? 'Tú' : message.autor;
        const role = document.createElement('span');
        role.className = 'role-tag-chat ' + (professional ? 'role-tag-pro' : 'role-tag-user');
        role.textContent = message.rol;
        author.append(name, role);
        content.appendChild(author);

        if (message.contenido) {
            const bubble = document.createElement('div');
            bubble.className = 'message-bubble';
            bubble.textContent = message.contenido;
            content.appendChild(bubble);
        }
        if (message.archivo_url) {
            const attachment = document.createElement('div');
            attachment.className = 'chat-attachment';
            const link = document.createElement('a');
            link.href = message.archivo_url;
            if (message.archivo_es_imagen) {
                link.target = '_blank';
                link.rel = 'noopener';
                const image = document.createElement('img');
                image.src = message.archivo_url;
                image.alt = 'Imagen adjunta: ' + message.archivo_nombre;
                image.loading = 'lazy';
                link.appendChild(image);
            } else {
                link.textContent = message.archivo_nombre;
            }
            attachment.appendChild(link);
            content.appendChild(attachment);
        }
        const time = document.createElement('span');
        time.className = 'msg-time';
        time.textContent = message.created_at;
        content.appendChild(time);
        row.append(avatar, content);
        messageList.appendChild(row);
        messageList.scrollTop = messageList.scrollHeight;
    }

    async function pollMessages() {
        try {
            const separator = messageList.dataset.pollUrl.includes('?') ? '&' : '?';
            const response = await fetch(
                messageList.dataset.pollUrl + separator + 'after=' + encodeURIComponent(lastMessageId),
                { credentials: 'same-origin', headers: { 'Accept': 'application/json' } }
            );
            if (!response.ok) throw new Error('Polling de chat respondió ' + response.status);
            const data = await response.json();
            data.messages.forEach(function (message) {
                appendMessage(message);
                lastMessageId = Math.max(lastMessageId, Number(message.id));
            });
        } catch (error) {
            console.warn('No se pudo actualizar la sala de chat.', error);
        }
    }

    window.setInterval(pollMessages, 5000);
})();

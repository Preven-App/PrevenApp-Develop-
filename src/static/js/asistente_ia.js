document.addEventListener('DOMContentLoaded', () => {
    const body = document.body;
    const apiUrl = body.dataset.apiUrl;
    const userKey = body.dataset.userKey || 'anon';
    const storageKey = `prevenapp_ia_chats_${userKey}`;

    const historyDrawer = document.getElementById('historyDrawer');
    const historyBackdrop = document.getElementById('historyBackdrop');
    const toggleHistoryDrawerBtn = document.getElementById('toggleHistoryDrawerBtn');
    const closeHistoryDrawerBtn = document.getElementById('closeHistoryDrawerBtn');
    const newChatBtn = document.getElementById('newChatBtn');
    const deleteSelectedChatsBtn = document.getElementById('deleteSelectedChatsBtn');
    const selectedCountEl = document.getElementById('selectedCount');
    const historyList = document.getElementById('chatHistoryList');
    const messagesContainer = document.getElementById('messagesContainer');
    const welcomeScreen = document.getElementById('welcomeScreen');
    const composerForm = document.getElementById('aiComposerForm');
    const promptInput = document.getElementById('aiPromptInput');
    const sendBtn = document.getElementById('aiSendBtn');

    let selectedIds = new Set();

    function openDrawer() {
        historyDrawer?.classList.add('open');
        historyBackdrop?.classList.add('open');
    }

    function closeDrawer() {
        historyDrawer?.classList.remove('open');
        historyBackdrop?.classList.remove('open');
    }

    toggleHistoryDrawerBtn?.addEventListener('click', openDrawer);
    closeHistoryDrawerBtn?.addEventListener('click', closeDrawer);
    historyBackdrop?.addEventListener('click', closeDrawer);

    function getCsrfToken() {
        const input = document.querySelector('#csrfForm input[name="csrfmiddlewaretoken"]');
        return input ? input.value : '';
    }

    function escapeHtml(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function formatBotText(rawText) {
        const safe = escapeHtml(rawText || '');
        return safe
            .replace(/^#{1,6}\s+(.*)$/gm, '<strong>$1</strong>')
            .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
            .replace(/(^|\n)(\s*)[-*]\s+/g, '$1$2• ');
    }

    function loadState() {
        try {
            const raw = localStorage.getItem(storageKey);
            if (raw) {
                const parsed = JSON.parse(raw);
                if (Array.isArray(parsed.chats) && parsed.chats.length > 0) {
                    return parsed;
                }
            }
        } catch (err) {
            console.error('Error cargando historial de IA:', err);
        }
        const initialId = String(Date.now());
        return {
            activeId: initialId,
            chats: [{ id: initialId, title: 'Nueva conversación', messages: [] }],
        };
    }

    let state = loadState();

    function saveState() {
        localStorage.setItem(storageKey, JSON.stringify(state));
    }

    function getActiveChat() {
        return state.chats.find((c) => c.id === state.activeId) || state.chats[0];
    }

    function updateSelectionButton() {
        if (!deleteSelectedChatsBtn || !selectedCountEl) return;
        const count = selectedIds.size;
        selectedCountEl.textContent = String(count);
        deleteSelectedChatsBtn.style.display = 'flex';
        deleteSelectedChatsBtn.disabled = count === 0;
        deleteSelectedChatsBtn.style.opacity = count === 0 ? '0.5' : '1';
    }

    function ensureAtLeastOneChat() {
        if (state.chats.length === 0) {
            const freshId = String(Date.now());
            state.chats.push({ id: freshId, title: 'Nueva conversación', messages: [] });
            state.activeId = freshId;
        } else if (!state.chats.some((c) => c.id === state.activeId)) {
            state.activeId = state.chats[0].id;
        }
    }

    function renderHistory() {
        if (!historyList) return;
        historyList.innerHTML = '';

        const existingIds = new Set(state.chats.map((c) => c.id));
        selectedIds = new Set([...selectedIds].filter((id) => existingIds.has(id)));
        updateSelectionButton();

        state.chats.forEach((chat) => {
            const item = document.createElement('div');
            item.className = `ia-history-item ${chat.id === state.activeId ? 'active' : ''}`;
            item.dataset.id = chat.id;

            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.className = 'ia-select-chat';
            checkbox.title = 'Elegir conversación';
            checkbox.checked = selectedIds.has(chat.id);
            checkbox.addEventListener('click', (e) => {
                e.stopPropagation();
                if (checkbox.checked) {
                    selectedIds.add(chat.id);
                } else {
                    selectedIds.delete(chat.id);
                }
                updateSelectionButton();
            });

            const titleSpan = document.createElement('span');
            titleSpan.className = 'ia-history-title';
            titleSpan.textContent = chat.title || 'Nueva conversación';

            const delBtn = document.createElement('button');
            delBtn.type = 'button';
            delBtn.className = 'ia-delete-chat';
            delBtn.title = 'Eliminar esta conversación';
            delBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';

            delBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                state.chats = state.chats.filter((c) => c.id !== chat.id);
                selectedIds.delete(chat.id);
                ensureAtLeastOneChat();
                saveState();
                renderHistory();
                renderMessages();
            });

            item.addEventListener('click', () => {
                state.activeId = chat.id;
                closeDrawer();
                saveState();
                renderHistory();
                renderMessages();
            });

            item.appendChild(checkbox);
            item.appendChild(titleSpan);
            item.appendChild(delBtn);
            historyList.appendChild(item);
        });
    }

    function createMessageElement(role, text, isError = false) {
        const row = document.createElement('div');
        row.className = `ia-message-row ${role}`;

        const avatar = document.createElement('div');
        avatar.className = 'ia-avatar';
        avatar.innerHTML = role === 'bot'
            ? '<i class="fa-solid fa-robot"></i>'
            : '<i class="fa-solid fa-user"></i>';

        const bubble = document.createElement('div');
        bubble.className = `ia-bubble ${isError ? 'error' : ''}`;

        if (role === 'bot' && !isError) {
            bubble.innerHTML = formatBotText(text);
        } else {
            bubble.textContent = text;
        }

        row.appendChild(avatar);
        row.appendChild(bubble);
        return row;
    }

    function renderMessages() {
        const chat = getActiveChat();
        messagesContainer.innerHTML = '';

        if (!chat.messages || chat.messages.length === 0) {
            messagesContainer.appendChild(welcomeScreen);
            welcomeScreen.style.display = 'block';
            return;
        }

        welcomeScreen.style.display = 'none';
        chat.messages.forEach((msg) => {
            messagesContainer.appendChild(createMessageElement(msg.role, msg.text, msg.isError));
        });
        messagesContainer.scrollTop = messagesContainer.scrollHeight;
    }

    function createNewChat() {
        const id = String(Date.now());
        state.chats.unshift({ id, title: 'Nueva conversación', messages: [] });
        state.activeId = id;
        closeDrawer();
        saveState();
        renderHistory();
        renderMessages();
        promptInput.focus();
    }

    async function sendPrompt(text) {
        const cleanText = (text || '').trim();
        if (!cleanText) return;

        const chat = getActiveChat();
        if (chat.messages.length === 0) {
            chat.title = cleanText.length > 34 ? `${cleanText.slice(0, 34)}...` : cleanText;
        }

        chat.messages.push({ role: 'user', text: cleanText, isError: false });
        saveState();
        renderHistory();
        renderMessages();

        promptInput.value = '';
        promptInput.style.height = 'auto';
        sendBtn.disabled = true;

        const typingRow = createMessageElement('bot', 'Pensando...', false);
        typingRow.id = 'typingIndicator';
        messagesContainer.appendChild(typingRow);
        messagesContainer.scrollTop = messagesContainer.scrollHeight;

        try {
            const response = await fetch(apiUrl, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCsrfToken(),
                },
                body: JSON.stringify({ mensaje: cleanText }),
            });

            const data = await response.json();
            document.getElementById('typingIndicator')?.remove();

            if (!response.ok || data.error) {
                const errMsg = data.error || 'No se pudo obtener respuesta del asistente.';
                chat.messages.push({ role: 'bot', text: errMsg, isError: true });
            } else {
                chat.messages.push({ role: 'bot', text: data.respuesta, isError: false });
            }
        } catch (err) {
            document.getElementById('typingIndicator')?.remove();
            chat.messages.push({
                role: 'bot',
                text: 'Error de conexión al comunicarse con el servidor.',
                isError: true,
            });
        } finally {
            sendBtn.disabled = false;
            saveState();
            renderMessages();
            promptInput.focus();
        }
    }

    document.querySelectorAll('.ia-prompt-tile').forEach((tile) => {
        tile.addEventListener('click', () => {
            sendPrompt(tile.dataset.prompt);
        });
    });

    composerForm.addEventListener('submit', (e) => {
        e.preventDefault();
        sendPrompt(promptInput.value);
    });

    promptInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendPrompt(promptInput.value);
        }
    });

    promptInput.addEventListener('input', () => {
        promptInput.style.height = 'auto';
        promptInput.style.height = `${Math.min(promptInput.scrollHeight, 150)}px`;
    });

    newChatBtn?.addEventListener('click', createNewChat);

    deleteSelectedChatsBtn?.addEventListener('click', () => {
        if (selectedIds.size === 0) return;
        state.chats = state.chats.filter((c) => !selectedIds.has(c.id));
        selectedIds.clear();
        ensureAtLeastOneChat();
        saveState();
        renderHistory();
        renderMessages();
    });

    renderHistory();
    renderMessages();
});
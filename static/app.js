const $ = (selector) => document.querySelector(selector);
const welcome = $('#welcome'), stream = $('#chat-stream'), composer = $('#composer-wrap');
const input = $('#file-input'), dropzone = $('#dropzone'), question = $('#question'), send = $('#send-button');
const toast = $('#toast');
let toastTimer, hasConversation = false;

function notify(message, error = false) {
  toast.textContent = message; toast.classList.toggle('error', error); toast.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.classList.remove('show'), 3300);
}
function safe(text) { const div = document.createElement('div'); div.textContent = text; return div.innerHTML; }
function renderDocuments(documents) {
  const list = $('#doc-list'); $('#doc-count').textContent = documents.length;
  list.innerHTML = documents.length ? documents.map(doc => `<div class="doc-item"><div class="file-icon">${safe(doc.filename.split('.').pop().toUpperCase())}</div><div class="doc-copy"><strong title="${safe(doc.title)}">${safe(doc.title)}</strong><small>${doc.chunk_count} note ${doc.chunk_count === 1 ? 'chunk' : 'chunks'}</small></div><button class="delete-doc" title="Remove ${safe(doc.title)}" aria-label="Remove ${safe(doc.title)}" data-delete="${safe(doc.id)}">×</button></div>`).join('') : '<div class="empty-note">Your notes will show up here.</div>';
  list.querySelectorAll('[data-delete]').forEach(button => button.addEventListener('click', () => removeDocument(button.dataset.delete)));
  dropzone.style.display = documents.length ? 'none' : 'flex';
  $('#suggestions').style.display = documents.length ? 'none' : 'block';
  if (hasConversation) dropzone.style.display = 'none';
}
async function loadDocuments() {
  try { const res = await fetch('/api/documents'); const data = await res.json(); renderDocuments(data.documents); $('#mode-label').textContent = data.llm_configured ? `AI answers · ${data.model}` : 'Local answers ready'; $('#mode-label').parentElement.title = data.llm_configured ? `Powered by ${data.model}` : 'Add an API key in .env to enable generated answers'; }
  catch { notify('Could not connect to DockerBuddy. Check that the app is running.', true); }
}
function pickFile() { input.click(); }
async function upload(file) {
  if (!file) return;
  const form = new FormData(); form.append('file', file);
  notify('Reading and indexing your notes…');
  try { const res = await fetch('/api/documents', { method: 'POST', body: form }); const data = await res.json(); if (!res.ok) throw new Error(data.error || 'Upload failed.'); renderDocuments([data.document, ...(await (await fetch('/api/documents')).json()).documents.filter(d => d.id !== data.document.id)]); notify(`Added “${data.document.title}” to your notes.`); }
  catch (error) { notify(error.message || 'Could not read that file.', true); }
  finally { input.value = ''; }
}
async function removeDocument(id) {
  try { const res = await fetch(`/api/documents/${encodeURIComponent(id)}`, { method: 'DELETE' }); const data = await res.json(); if (!res.ok) throw new Error(data.error); await loadDocuments(); notify('Note removed.'); }
  catch (error) { notify(error.message || 'Could not remove that note.', true); }
}
function showChat() { hasConversation = true; welcome.hidden = true; stream.classList.add('visible'); dropzone.style.display = 'none'; $('#suggestions').style.display = 'none'; }
function addUser(text) { const node = document.createElement('div'); node.className = 'message user-message'; node.innerHTML = `<div class="user-bubble">${safe(text)}</div>`; stream.append(node); }
function addTyping() { const node = document.createElement('div'); node.className = 'message assistant-message'; node.innerHTML = '<div class="assistant-avatar">🐳</div><div class="answer-card"><div class="typing"><i></i><i></i><i></i></div></div>'; stream.append(node); stream.scrollTop = stream.scrollHeight; return node; }
function formatAnswer(text) {
  const parts = text.split(/```/);
  return parts.map((part, index) => index % 2 ? `<pre><code>${safe(part.replace(/^\w+\n/, '').trim())}</code></pre>` : safe(part).replace(/`([^`]+)`/g, '<code>$1</code>')).join('');
}
function addAnswer(answer, mode) {
  const match = answer.match(/(?:^|\n)Source:\s*(.*)$/is); const body = match ? answer.slice(0, match.index).trim() : answer;
  const source = match ? match[1].trim() : '';
  const node = document.createElement('div'); node.className = 'message assistant-message';
  node.innerHTML = `<div class="assistant-avatar">🐳</div><div class="answer-card"><div class="answer-text">${formatAnswer(body)}</div>${source ? `<div class="source-line"><strong>Source:</strong> ${safe(source)}</div>` : ''}<div class="answer-tag">${mode === 'local' ? 'From your notes · local answer' : mode === 'llm' ? 'Grounded in your notes' : 'DockerBuddy'}</div></div>`;
  stream.append(node); stream.scrollTop = stream.scrollHeight;
}
async function ask(text = question.value.trim()) {
  if (!text || send.disabled) return;
  showChat(); addUser(text); question.value = ''; question.style.height = '30px';
  const loading = addTyping(); send.disabled = true;
  try { const res = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: text }) }); const data = await res.json(); if (!res.ok) throw new Error(data.error || 'Something went wrong.'); loading.remove(); addAnswer(data.answer, data.mode); }
  catch (error) { loading.remove(); addAnswer(error.message || 'Could not get an answer. Please try again.', 'guardrail'); }
  finally { send.disabled = false; question.focus(); }
}
$('#browse-files').addEventListener('click', pickFile); $('#add-notes').addEventListener('click', pickFile);
input.addEventListener('change', () => upload(input.files[0]));
['dragenter', 'dragover'].forEach(type => dropzone.addEventListener(type, event => { event.preventDefault(); dropzone.classList.add('dragover'); }));
['dragleave', 'drop'].forEach(type => dropzone.addEventListener(type, event => { event.preventDefault(); dropzone.classList.remove('dragover'); }));
dropzone.addEventListener('drop', event => upload(event.dataTransfer.files[0]));
$('#send-button').addEventListener('click', () => ask());
question.addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); ask(); } });
question.addEventListener('input', () => { question.style.height = '30px'; question.style.height = `${Math.min(question.scrollHeight, 100)}px`; });
document.querySelectorAll('.suggestion-list button').forEach(button => button.addEventListener('click', () => ask(button.textContent)));
const dialog = $('#setup-dialog');
$('#setup-help').addEventListener('click', () => dialog.showModal()); $('#help-button').addEventListener('click', () => dialog.showModal());
$('#dialog-close').addEventListener('click', () => dialog.close()); $('#dialog-done').addEventListener('click', () => dialog.close());
dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
$('#notes-link').addEventListener('click', () => { document.querySelector('.sidebar').scrollIntoView({ behavior: 'smooth' }); document.querySelector('.docs-heading').scrollIntoView({ behavior: 'smooth', block: 'center' }); });
loadDocuments();

/**
 * AutoVid AI — Frontend Application Logic
 * Handles form submission, WebSocket progress, UI state management, and video playback.
 */

// === State ===
let currentJobId = null;
let ws = null;
let allVoices = [];       // Cache of all loaded voices
let currentProvider = 'edge-tts';
const API_BASE = '';

// === DOM Elements ===
const elements = {
    // Nav
    navGenerator: document.getElementById('nav-generator'),
    navHistory: document.getElementById('nav-history'),
    viewGenerator: document.getElementById('view-generator'),
    viewHistory: document.getElementById('view-history'),
    
    // Form
    generateForm: document.getElementById('generate-form'),
    topicInput: document.getElementById('topic-input'),
    topicChars: document.getElementById('topic-chars'),
    styleSelect: document.getElementById('style-select'),
    durationSelect: document.getElementById('duration-select'),
    voiceSearch: document.getElementById('voice-search'),
    voiceSelect: document.getElementById('voice-select'),
    voiceCount: document.getElementById('voice-count'),
    musicSelect: document.getElementById('music-select'),
    generateBtn: document.getElementById('generate-btn'),
    providerEdge: document.getElementById('provider-edge'),
    providerElevenlabs: document.getElementById('provider-elevenlabs'),
    
    // Sections
    inputSection: document.getElementById('input-section'),
    progressSection: document.getElementById('progress-section'),
    resultSection: document.getElementById('result-section'),

    // Progress
    progressTitle: document.getElementById('progress-title'),
    progressPercent: document.getElementById('progress-percent'),
    progressBar: document.getElementById('progress-bar'),
    pipelineStages: document.getElementById('pipeline-stages'),
    logFeed: document.getElementById('log-feed'),
    currentMessage: document.getElementById('current-message'),

    // Result
    videoPlayer: document.getElementById('video-player'),
    downloadBtn: document.getElementById('download-btn'),
    newVideoBtn: document.getElementById('new-video-btn'),
    resultTopic: document.getElementById('result-topic'),
    scriptContent: document.getElementById('script-content'),

    // History
    videoGrid: document.getElementById('video-grid'),
    emptyHistory: document.getElementById('empty-history'),
    goGenerateBtn: document.getElementById('go-generate-btn'),
};

// === Pipeline stage order for tracking ===
const STAGE_ORDER = [
    'generating_script',
    'decomposing_scenes',
    'fetching_images',
    'generating_voice',
    'generating_subtitles',
    'assembling_video',
];

// ========================
// Initialization
// ========================

document.addEventListener('DOMContentLoaded', () => {
    initNavigation();
    initForm();
    initProviderToggle();
    loadVoices();
    loadMusic();
    loadHistory();
});

function initNavigation() {
    document.querySelectorAll('.nav-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const view = btn.dataset.view;
            switchView(view);
        });
    });

    if (elements.goGenerateBtn) {
        elements.goGenerateBtn.addEventListener('click', () => switchView('generator'));
    }
}

function switchView(view) {
    document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
    document.querySelector(`[data-view="${view}"]`)?.classList.add('active');
    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    document.getElementById(`view-${view}`)?.classList.add('active');

    if (view === 'history') {
        loadHistory();
    }
}

// ========================
// Provider Toggle
// ========================

function initProviderToggle() {
    document.querySelectorAll('.provider-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const provider = btn.dataset.provider;
            
            // Update active state
            document.querySelectorAll('.provider-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            
            currentProvider = provider;
            
            // Reload voices for the selected provider
            loadVoices();
        });
    });
}

// ========================
// Form Handling
// ========================

function initForm() {
    // Character counter
    elements.topicInput.addEventListener('input', () => {
        elements.topicChars.textContent = elements.topicInput.value.length;
    });

    // Voice search filter
    elements.voiceSearch.addEventListener('input', () => {
        filterVoices(elements.voiceSearch.value);
    });

    // Form submission
    elements.generateForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        await startGeneration();
    });

    // New video button
    elements.newVideoBtn.addEventListener('click', resetToForm);
}

async function startGeneration() {
    const topic = elements.topicInput.value.trim();
    if (!topic) return;

    const requestData = {
        topic,
        style: elements.styleSelect.value,
        duration: parseInt(elements.durationSelect.value),
        voice_id: elements.voiceSelect.value || null,
        music_filename: elements.musicSelect.value || null,
    };

    // Disable button
    elements.generateBtn.disabled = true;
    elements.generateBtn.querySelector('.btn-text').textContent = 'Starting...';
    elements.generateBtn.querySelector('.btn-icon').innerHTML = '<div class="spinner"></div>';

    try {
        const response = await fetch(`${API_BASE}/api/generate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(requestData),
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to start generation');
        }

        const data = await response.json();
        currentJobId = data.job_id;

        showProgressView(topic);
        connectWebSocket(currentJobId);

    } catch (error) {
        alert(`Error: ${error.message}`);
        resetGenerateButton();
    }
}

function showProgressView(topic) {
    elements.inputSection.classList.add('hidden');
    elements.progressSection.classList.remove('hidden');
    elements.resultSection.classList.add('hidden');
    elements.progressTitle.textContent = `Generating: "${topic.substring(0, 60)}${topic.length > 60 ? '...' : ''}"`;
    
    document.querySelectorAll('.stage').forEach(s => {
        s.classList.remove('active', 'completed');
        s.querySelector('.stage-status').className = 'stage-status pending';
        s.querySelector('.stage-status').textContent = 'Pending';
    });

    elements.logFeed.innerHTML = '';
    elements.progressBar.style.width = '0%';
    elements.progressPercent.textContent = '0%';
}

function resetToForm() {
    elements.inputSection.classList.remove('hidden');
    elements.progressSection.classList.add('hidden');
    elements.resultSection.classList.add('hidden');
    resetGenerateButton();
    currentJobId = null;
    if (ws) {
        ws.close();
        ws = null;
    }
}

function resetGenerateButton() {
    elements.generateBtn.disabled = false;
    elements.generateBtn.querySelector('.btn-text').textContent = 'Generate Video';
    elements.generateBtn.querySelector('.btn-icon').innerHTML = `
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
            <path d="M6 4L16 10L6 16V4Z" fill="currentColor"/>
        </svg>`;
}

// ========================
// WebSocket Progress
// ========================

function connectWebSocket(jobId) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/${jobId}`;

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        console.log('WebSocket connected');
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        updateProgress(data);
    };

    ws.onclose = () => {
        console.log('WebSocket closed');
        if (currentJobId) {
            startPolling(currentJobId);
        }
    };

    ws.onerror = (error) => {
        console.error('WebSocket error:', error);
        startPolling(jobId);
    };
}

function startPolling(jobId) {
    const pollInterval = setInterval(async () => {
        try {
            const response = await fetch(`${API_BASE}/api/status/${jobId}`);
            if (response.ok) {
                const data = await response.json();
                updateProgress(data);
                
                if (data.status === 'completed' || data.status === 'failed') {
                    clearInterval(pollInterval);
                }
            }
        } catch (e) {
            console.error('Polling error:', e);
        }
    }, 2000);
}

function updateProgress(data) {
    elements.progressPercent.textContent = `${data.progress}%`;
    elements.progressBar.style.width = `${data.progress}%`;
    elements.currentMessage.textContent = data.message;

    const currentStageIdx = STAGE_ORDER.indexOf(data.status);
    STAGE_ORDER.forEach((stage, idx) => {
        const stageEl = document.querySelector(`[data-stage="${stage}"]`);
        if (!stageEl) return;

        const statusEl = stageEl.querySelector('.stage-status');
        stageEl.classList.remove('active', 'completed');

        if (idx < currentStageIdx) {
            stageEl.classList.add('completed');
            statusEl.className = 'stage-status completed';
            statusEl.textContent = '✓ Done';
        } else if (idx === currentStageIdx) {
            stageEl.classList.add('active');
            statusEl.className = 'stage-status active';
            statusEl.textContent = 'In Progress';
        } else {
            statusEl.className = 'stage-status pending';
            statusEl.textContent = 'Pending';
        }
    });

    if (data.logs && data.logs.length > 0) {
        elements.logFeed.innerHTML = data.logs
            .map(log => `<div class="log-entry">${escapeHtml(log)}</div>`)
            .join('');
        elements.logFeed.scrollTop = elements.logFeed.scrollHeight;
    }

    if (data.status === 'completed') {
        STAGE_ORDER.forEach(stage => {
            const stageEl = document.querySelector(`[data-stage="${stage}"]`);
            if (stageEl) {
                stageEl.classList.remove('active');
                stageEl.classList.add('completed');
                const statusEl = stageEl.querySelector('.stage-status');
                statusEl.className = 'stage-status completed';
                statusEl.textContent = '✓ Done';
            }
        });
        setTimeout(() => showResult(data), 1000);
    }

    if (data.status === 'failed') {
        elements.progressTitle.textContent = '❌ Generation Failed';
        elements.currentMessage.textContent = data.error || 'An unknown error occurred';
        elements.currentMessage.style.color = 'var(--accent-red)';

        const failedStage = document.querySelector(`[data-stage="${STAGE_ORDER[currentStageIdx]}"]`);
        if (failedStage) {
            failedStage.querySelector('.stage-status').className = 'stage-status failed';
            failedStage.querySelector('.stage-status').textContent = '✗ Failed';
        }
    }
}

// ========================
// Result Display
// ========================

async function showResult(data) {
    elements.progressSection.classList.add('hidden');
    elements.resultSection.classList.remove('hidden');
    elements.resultTopic.textContent = data.topic;

    const videoUrl = `${API_BASE}/api/video/${data.job_id}/final_video.mp4`;
    elements.videoPlayer.src = videoUrl;
    elements.downloadBtn.href = videoUrl;
    elements.downloadBtn.download = `autovid_${data.job_id.slice(0, 8)}.mp4`;

    try {
        const scriptResp = await fetch(`${API_BASE}/api/video/${data.job_id}/script`);
        if (scriptResp.ok) {
            const script = await scriptResp.json();
            renderScript(script);
        }
    } catch (e) {
        console.error('Failed to load script:', e);
    }
}

function renderScript(script) {
    let html = `<h3 style="color: var(--accent-purple); margin-bottom: 12px;">${escapeHtml(script.title)}</h3>`;
    html += `<div class="script-section"><em>${escapeHtml(script.hook)}</em></div>`;

    for (const section of script.sections) {
        html += `
            <div class="script-section">
                <div class="script-section-title">${escapeHtml(section.section_title)}</div>
                <p>${escapeHtml(section.content)}</p>
            </div>`;
    }

    html += `<div class="script-section"><em>${escapeHtml(script.conclusion)}</em></div>`;
    elements.scriptContent.innerHTML = html;
}

// ========================
// Voice Loading (Edge TTS + ElevenLabs)
// ========================

async function loadVoices() {
    elements.voiceSelect.innerHTML = '<option value="">Loading voices...</option>';
    elements.voiceCount.textContent = 'Loading...';
    elements.voiceSearch.value = '';

    try {
        const response = await fetch(`${API_BASE}/api/voices`);
        if (response.ok) {
            allVoices = await response.json();
            renderVoiceDropdown(allVoices);
            elements.voiceCount.textContent = `${allVoices.length} voices`;
        }
    } catch (e) {
        console.error('Failed to load voices:', e);
        elements.voiceSelect.innerHTML = '<option value="">Failed to load voices</option>';
        elements.voiceCount.textContent = 'Error';
    }
}

function renderVoiceDropdown(voices) {
    if (voices.length === 0) {
        elements.voiceSelect.innerHTML = '<option value="">No voices available</option>';
        return;
    }

    // Group voices by language
    const grouped = {};
    for (const v of voices) {
        const lang = v.language || 'Unknown';
        if (!grouped[lang]) grouped[lang] = [];
        grouped[lang].push(v);
    }

    // Sort languages alphabetically, but put English variants first
    const sortedLangs = Object.keys(grouped).sort((a, b) => {
        const aIsEn = a.startsWith('English');
        const bIsEn = b.startsWith('English');
        if (aIsEn && !bIsEn) return -1;
        if (!aIsEn && bIsEn) return 1;
        return a.localeCompare(b);
    });

    let html = '<option value="">-- Select a voice --</option>';

    for (const lang of sortedLangs) {
        const langVoices = grouped[lang];
        html += `<optgroup label="🌐 ${escapeHtml(lang)} (${langVoices.length})">`;
        
        for (const v of langVoices) {
            const genderIcon = v.gender === 'Female' ? '♀️' : v.gender === 'Male' ? '♂️' : '⚡';
            const displayName = v.name || v.voice_id;
            html += `<option value="${escapeHtml(v.voice_id)}">${genderIcon} ${escapeHtml(displayName)}</option>`;
        }
        
        html += '</optgroup>';
    }

    elements.voiceSelect.innerHTML = html;

    // Default to a good English voice
    const defaultVoice = voices.find(v => v.voice_id === 'en-US-JennyNeural') 
        || voices.find(v => v.voice_id === 'en-US-GuyNeural')
        || voices.find(v => v.locale?.startsWith('en'));
    if (defaultVoice) {
        elements.voiceSelect.value = defaultVoice.voice_id;
    }
}

function filterVoices(searchTerm) {
    const term = searchTerm.toLowerCase().trim();
    
    if (!term) {
        renderVoiceDropdown(allVoices);
        return;
    }

    const filtered = allVoices.filter(v => {
        const searchable = `${v.name} ${v.language} ${v.gender} ${v.locale} ${v.voice_id}`.toLowerCase();
        return searchable.includes(term);
    });

    renderVoiceDropdown(filtered);
    elements.voiceCount.textContent = `${filtered.length}/${allVoices.length} voices`;
}

// ========================
// Load Music
// ========================

async function loadMusic() {
    try {
        const response = await fetch(`${API_BASE}/api/music`);
        if (response.ok) {
            const music = await response.json();
            let options = '<option value="">🎵 Auto-select (random)</option>';
            options += music.map(m =>
                `<option value="${m.filename}">🎶 ${escapeHtml(m.name)}</option>`
            ).join('');
            elements.musicSelect.innerHTML = options;
        }
    } catch (e) {
        elements.musicSelect.innerHTML = '<option value="">No music available</option>';
    }
}

// ========================
// History View
// ========================

async function loadHistory() {
    try {
        const response = await fetch(`${API_BASE}/api/videos`);
        if (response.ok) {
            const videos = await response.json();
            if (videos.length === 0) {
                elements.videoGrid.innerHTML = `
                    <div class="empty-state">
                        <div class="empty-icon">🎬</div>
                        <p>No videos generated yet. Create your first one!</p>
                        <button class="btn btn-primary btn-sm" onclick="switchView('generator')">Generate Video</button>
                    </div>`;
                return;
            }

            elements.videoGrid.innerHTML = videos.map(v => `
                <div class="video-card" onclick="playHistoryVideo('${v.job_id}', '${escapeHtml(v.topic)}')">
                    <div class="video-thumb">🎬</div>
                    <div class="video-card-info">
                        <div class="video-card-title">${escapeHtml(v.topic)}</div>
                        <div class="video-card-meta">
                            <span>${formatDate(v.created_at)}</span>
                            <span class="video-card-badge">${v.style}</span>
                        </div>
                    </div>
                </div>
            `).join('');
        }
    } catch (e) {
        console.error('Failed to load history:', e);
    }
}

function playHistoryVideo(jobId, topic) {
    switchView('generator');
    
    elements.inputSection.classList.add('hidden');
    elements.progressSection.classList.add('hidden');
    elements.resultSection.classList.remove('hidden');

    elements.resultTopic.textContent = topic;
    const videoUrl = `${API_BASE}/api/video/${jobId}/final_video.mp4`;
    elements.videoPlayer.src = videoUrl;
    elements.downloadBtn.href = videoUrl;
    elements.downloadBtn.download = `autovid_${jobId.slice(0, 8)}.mp4`;
}

// ========================
// Utilities
// ========================

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatDate(isoString) {
    try {
        const date = new Date(isoString);
        return date.toLocaleDateString('en-US', {
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
        });
    } catch {
        return isoString;
    }
}

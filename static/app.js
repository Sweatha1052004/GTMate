document.addEventListener('DOMContentLoaded', () => {
  const analyzeBtn = document.getElementById('analyzeBtn');
  const resultEl = document.getElementById('result');
  const historyList = document.getElementById('historyList');

  async function loadHistory() {
    try {
      const res = await fetch('/api/history');
      const data = await res.json();
      if (data.status === 'ok') {
        historyList.innerHTML = '';
        (data.history || []).slice(0,5).forEach(h => {
          const li = document.createElement('li');
          li.textContent = `${h.created_at} · ${h.feature} · ${h.url}`;
          historyList.appendChild(li);
        });
      }
    } catch (e) {
      console.warn('Failed loading history', e);
    }
  }

  analyzeBtn.addEventListener('click', async () => {
    const company = document.getElementById('company').value.trim();
    const feature = document.getElementById('feature').value;
    const force_fresh = document.getElementById('force_fresh').checked;
    const nebius_key = document.getElementById('nebius_key').value.trim();
    const smartcrawler_key = document.getElementById('smartcrawler_key').value.trim();

    resultEl.textContent = 'Running analysis... This may take a few moments.';

    try {
      const res = await fetch('/api/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ company, feature, force_fresh, nebius_key, smartcrawler_key })
      });
      const data = await res.json();
      if (data.status === 'ok') {
        resultEl.textContent = data.content;
        loadHistory();
      } else {
        resultEl.textContent = `Error: ${data.message || 'Unknown'}`;
      }
    } catch (e) {
      resultEl.textContent = `Request failed: ${e}`;
    }
  });

  loadHistory();
});

const endpoint = '/stargate/get/retro_silence';
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function getState() {
  const response = await fetch(endpoint, { cache: 'no-store' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const state = await response.json();
  if (state.success !== true || typeof state.active !== 'boolean') {
    throw new Error('Silence status unavailable');
  }
  return state;
}

function reflect(button, state) {
  const pending = state.active !== state.requested;
  button.classList.toggle('silence-mode-on', state.active);
  button.classList.toggle('silence-mode-off', !state.active);
  button.title = pending ? 'Silence: waiting for Stargate restart'
    : `Silence Mode ${state.active ? 'ON' : 'OFF'}`;
}

export function initializeSilence(button = document.querySelector('.a-silence-mode')) {
  if (!button || button.dataset.silenceBound) return;
  button.dataset.silenceBound = 'true';
  if (!document.querySelector('[data-retro-silence-styles]')) {
    const stylesheet = document.createElement('link');
    stylesheet.rel = 'stylesheet';
    stylesheet.href = '/retro/css/retro_silence.css?v=2';
    stylesheet.dataset.retroSilenceStyles = '';
    document.head.append(stylesheet);
  }
  let updating = false;
  const refresh = async () => {
    if (updating) return;
    try {
      const state = await getState();
      if (!updating) reflect(button, state);
    } catch {
      button.title = 'Silence status unavailable';
    }
  };
  refresh();
  window.addEventListener('focus', refresh);
  button.closest('.dropdown')?.querySelector('.dropbtn, .dropdown-toggle')
    ?.addEventListener('click', refresh);
  button.addEventListener('click', async (event) => {
    event.preventDefault();
    if (updating) return;
    updating = true;
    try {
      const current = await getState();
      const enabled = !current.active;
      if (!confirm(enabled
        ? 'Enable Silence and restart Stargate with simulated hardware?'
        : 'Exit Silence and restart Stargate with the saved hardware settings?')) return;
      const response = await fetch('/stargate/update/retro_silence', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const result = await response.json();
      if (result.success !== true) throw new Error(result.message || 'Request rejected');
      reflect(button, result);
      for (let attempt = 0; attempt < 45; attempt++) {
        await delay(1000);
        const state = await getState().catch(() => null);
        if (state?.active === enabled && state.requested === enabled) {
          reflect(button, state);
          return;
        }
      }
      throw new Error('Stargate did not confirm the requested mode after restart');
    } catch (error) {
      button.title = 'Silence change was not confirmed';
      alert(`Silence: ${error.message}`);
    } finally {
      updating = false;
    }
  });
}

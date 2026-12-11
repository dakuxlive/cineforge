/* ReelForge front-end — plain JS, no external requests.
   All state comes from the API; only UI preferences (aspect, length, mode)
   are kept in localStorage. Session is a server cookie. */

(function () {
  'use strict';

  var $app = document.getElementById('app');
  var $modal = document.getElementById('modal-root');

  /* ---------------- state ---------------- */
  var state = {
    me: null,            // {username, role, credits, daily_allowance, unlimited}
    credits: null,       // {balance, daily_allowance, unlimited, refresh_at, history[]}
    projects: [],
    project: null,       // {project, assets, ingredients, scenes}
    clip: null,          // clip detail object
    view: 'home',        // home | project | clip | credits | admin | scenebuilder
    cost: null,          // live cost for current settings
    jobs: {},            // job_id -> job status (polled)
    settings: loadPrefs(),
    selectedIngredients: [],   // ingredient objects attached to the prompt
    startImage: null, endImage: null, // uploaded asset objects for Frames mode
    filter: 'all', sort: 'recent',
    sceneSelection: [],  // clip ids picked for scenebuilder
    sceneResult: null,
    toast: null
  };

  function loadPrefs() {
    try {
      var p = JSON.parse(localStorage.getItem('reelforge_prefs') || '{}');
      return {
        videoType: p.videoType || 'ingredients', // text | frames | ingredients
        aspect: p.aspect || '16:9',
        seconds: p.seconds || 8,
        outputs: p.outputs || 1
      };
    } catch (e) {
      return { videoType: 'ingredients', aspect: '16:9', seconds: 8, outputs: 1 };
    }
  }
  function savePrefs() {
    try { localStorage.setItem('reelforge_prefs', JSON.stringify(state.settings)); } catch (e) {}
  }

  /* ---------------- API helpers ---------------- */
  function api(path, opts) {
    opts = opts || {};
    return fetch(path, {
      method: opts.method || 'GET',
      headers: opts.body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
      body: opts.body instanceof FormData ? opts.body
        : (opts.body ? JSON.stringify(opts.body) : undefined),
      credentials: 'same-origin'
    }).then(function (res) {
      if (res.status === 204) return null;
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) {
          var err = new Error(data && data.detail || data && data.error || ('Request fail ho gayi (' + res.status + ')'));
          err.status = res.status; err.data = data;
          throw err;
        }
        return data;
      });
    }).catch(function (err) {
      if (err instanceof TypeError) {
        var net = new Error('Connection nahi mil raha, dobara try karein');
        net.status = 0; throw net;
      }
      throw err;
    });
  }
  function showError(err) {
    var msg;
    if (err.status === 402) msg = 'Credit khatam ho gaye hain. Credit khareedein ya kal ka wait karein.';
    else if (err.status === 503) msg = 'Engine tayyar nahi hai, thodi der baad try karein';
    else if (err.status === 0) msg = 'Connection nahi mil raha, dobara try karein';
    else msg = err.message || 'Kuch ghalat ho gaya, dobara try karein';
    state.toast = msg;
    render();
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function fmtDate(d) {
    if (!d) return '—';
    try { return new Date(d).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }); }
    catch (e) { return String(d); }
  }
  function fmtDur(sec) {
    if (sec == null) return '';
    var s = Math.round(sec);
    return '0:' + String(s).padStart(2, '0');
  }
  function modeForCost() {
    return state.settings.videoType === 'frames' ? 'frames'
      : state.settings.videoType === 'text' ? 'text' : 'ingredients';
  }
  function fallbackCost() {
    // Fallback only while the live cost is loading: 8s = 10, 4s = 5, per output.
    return (state.settings.seconds === 8 ? 10 : 5) * state.settings.outputs;
  }

  /* ---------------- auth / credits ---------------- */
  function refreshMe() {
    return api('/api/auth/me').then(function (me) { state.me = me; return me; });
  }
  function refreshCredits() {
    return api('/api/credits').then(function (c) { state.credits = c; return c; })
      .catch(function () { /* credits view shows its own error */ });
  }
  function refreshCost() {
    var q = '/api/credits/cost?mode=' + modeForCost()
      + '&seconds=' + state.settings.seconds + '&outputs=' + state.settings.outputs;
    return api(q).then(function (r) { state.cost = r.cost; renderPromptBar(); })
      .catch(function () { state.cost = fallbackCost(); renderPromptBar(); });
  }
  function creditsLabel() {
    if (state.me && state.me.unlimited) return 'Unlimited';
    if (state.credits != null) return state.credits.balance + ' credit';
    if (state.me) return state.me.credits + ' credit';
    return '—';
  }
  function isOutOfCredits() {
    if (state.me && state.me.unlimited) return false;
    if (state.credits != null) return state.credits.balance <= 0;
    return state.me ? state.me.credits <= 0 : false;
  }

  /* ---------------- navigation ---------------- */
  function go(view, arg) {
    state.view = view;
    closeModal();
    if (view === 'home') { loadHome(); }
    else if (view === 'project') { loadProject(arg); }
    else if (view === 'clip') { loadClip(arg); }
    else if (view === 'credits') { loadCreditsView(); }
    else if (view === 'admin') { loadAdmin(); }
    else if (view === 'scenebuilder') { state.sceneSelection = []; state.sceneResult = null; render(); }
    else render();
  }

  /* ---------------- top bar ---------------- */
  function topbar(opts) {
    opts = opts || {};
    var back = opts.back ? '<button class="icon-btn" data-act="back" aria-label="Wapas">←</button>' : '';
    var title = opts.title || '<span class="logo"><span class="mark">◆</span>ReelForge</span>';
    var creditsPill = state.me
      ? '<button class="pill ' + (state.me.unlimited ? 'unlimited' : (isOutOfCredits() ? 'low' : '')) + '" data-act="credits">'
        + (state.me.unlimited ? 'Unlimited credit' : esc(creditsLabel())) + '</button>' : '';
    return '<header class="topbar">' + back + title
      + '<span class="spacer"></span>' + creditsPill
      + (opts.extra || '')
      + '<div class="menu"><button class="icon-btn" data-act="menu" aria-label="Menu">⋮</button>'
      + '<div class="menu-list hidden" id="top-menu">'
      + '<a href="/static/privacy.html?v=6" target="_blank" rel="noopener">Privacy</a>'
      + (state.me && state.me.role === 'admin' ? '<button data-act="admin">Admin panel</button>' : '')
      + '<button data-act="credits">Mere credit</button>'
      + '<button data-act="logout" class="danger">Logout</button>'
      + '</div></div></header>';
  }

  /* ---------------- views ---------------- */
  function renderAuth() {
    $app.innerHTML =
      '<div class="auth-wrap"><div class="auth-card">'
      + '<div class="logo"><span class="mark">◆</span>ReelForge</div>'
      + '<p class="tagline">Apni tasveer aur prompt se AI video banayein.<br>Rozana 50 muft credit — admin ke liye unlimited.</p>'
      + '<div class="tabs"><button id="tab-login" class="active" data-act="tab-login">Login</button>'
      + '<button id="tab-register" data-act="tab-register">Naya account</button></div>'
      + '<form id="auth-form">'
      + '<div class="field"><label for="auth-user">Username</label><input id="auth-user" name="username" required autocomplete="username"></div>'
      + '<div class="field"><label for="auth-pass">Password</label><input id="auth-pass" name="password" type="password" required autocomplete="current-password"></div>'
      + '<div class="error" id="auth-error"></div>'
      + '<button class="btn block" type="submit" id="auth-submit">Login karein</button>'
      + '</form>'
      + '<p class="auth-foot"><a href="/static/privacy.html?v=6" target="_blank" rel="noopener">Privacy policy</a></p>'
      + '</div></div>';
    var mode = 'login';
    var form = document.getElementById('auth-form');
    var submit = document.getElementById('auth-submit');
    document.querySelector('[data-act="tab-login"]').addEventListener('click', function () {
      mode = 'login'; submit.textContent = 'Login karein';
      document.getElementById('tab-login').classList.add('active');
      document.getElementById('tab-register').classList.remove('active');
    });
    document.querySelector('[data-act="tab-register"]').addEventListener('click', function () {
      mode = 'register'; submit.textContent = 'Account banayein';
      document.getElementById('tab-register').classList.add('active');
      document.getElementById('tab-login').classList.remove('active');
    });
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var u = document.getElementById('auth-user').value.trim();
      var p = document.getElementById('auth-pass').value;
      var errBox = document.getElementById('auth-error');
      errBox.textContent = '';
      api('/api/auth/' + mode, { method: 'POST', body: { username: u, password: p } })
        .then(function () { return refreshMe(); })
        .then(function () { refreshCredits(); go('home'); })
        .catch(function (err) { errBox.textContent = err.message; });
    });
  }

  function loadHome() {
    api('/api/projects').then(function (list) {
      state.projects = Array.isArray(list) ? list : (list.projects || []);
      render();
    }).catch(showError);
    render();
  }
  function renderHome() {
    var cards = state.projects.map(function (p) {
      return '<div class="card"><h3>' + esc(p.title || 'Bina naam ka project') + '</h3>'
        + '<p class="meta">' + fmtDate(p.updated_at || p.created_at) + '</p>'
        + '<div class="actions"><button class="btn small" data-act="open-project" data-id="' + p.id + '">Kholein</button>'
        + '<button class="btn ghost small" data-act="rename-project" data-id="' + p.id + '" data-title="' + esc(p.title || '') + '">Naam badlein</button>'
        + '<button class="btn danger small" data-act="delete-project" data-id="' + p.id + '">Delete</button></div></div>';
    }).join('');
    $app.innerHTML = topbar()
      + '<main class="page"><h1>Mere projects</h1>'
      + '<p class="sub">Pehle project kholein ya neeche se naya banayein.</p>'
      + (state.projects.length === 0
        ? '<div class="empty">Abhi koi project nahi — neeche se naya project banayein</div>'
        : '<div class="grid">' + cards + '</div>')
      + '</main>'
      + '<button class="btn fab" data-act="new-project">+ Naya project</button>'
      + toastHtml();
  }

  function loadProject(id) {
    var same = !!(state.project && state.project.project
      && state.project.project.id === id);
    api('/api/projects/' + id).then(function (data) {
      state.project = data;
      if (!same) {
        state.selectedIngredients = [];
        state.startImage = null; state.endImage = null;
        state.jobs = {};
      }
      render();
      refreshCost();
    }).catch(showError);
    render();
  }
  function projectAssets() {
    var p = state.project; if (!p) return [];
    var list = (p.clips || []).slice();
    if (state.filter === 'videos') list = list.filter(function (a) { return (a.kind || 'video') === 'video'; });
    if (state.sort === 'az') list.sort(function (a, b) { return (a.title || '').localeCompare(b.title || ''); });
    else if (state.sort === 'duration') list.sort(function (a, b) { return (b.seconds || 0) - (a.seconds || 0); });
    else list.sort(function (a, b) { return new Date(b.created_at || 0) - new Date(a.created_at || 0); });
    return list;
  }
  function renderProject() {
    var p = state.project;
    if (!p) { $app.innerHTML = topbar() + '<main class="page"><p>Project load ho raha hai…</p></main>'; return; }
    var proj = p.project || {};
    var assets = projectAssets();
    var ings = (p.ingredients || []).map(function (g) {
      return '<span class="ing-chip">' + (g.url ? '<img src="' + esc(g.url) + '" alt="">' : '')
        + '<span><b>' + esc(g.name) + '</b> <span class="kind">' + esc(kindLabel(g.kind)) + '</span></span></span>';
    }).join('');
    var tiles = assets.map(function (a) {
      var thumb = a.thumb_url ? '<img src="' + esc(a.thumb_url) + '" alt="">'
        : (a.url ? '<video src="' + esc(a.url) + '" muted preload="metadata"></video>' : '<div class="ph">Video</div>');
      return '<button class="tile' + (a.favorite ? ' fav' : '') + '" data-act="open-clip" data-id="' + a.id + '">'
        + '<span class="thumb">' + thumb + '<span class="dur">' + fmtDur(a.seconds) + '</span></span>'
        + '<span class="body"><h4>' + esc(a.title || 'Video') + '</h4><p>' + fmtDate(a.created_at) + '</p></span></button>';
    }).join('');
    var jobCards = Object.keys(state.jobs).map(function (jid) {
      var j = state.jobs[jid];
      var label = j.status === 'generating' ? 'Ban raha hai…'
        : j.status === 'queued' ? 'Qataar mein hai…'
        : j.status === 'pool_busy' ? 'GPU pool busy hai — free GPU pool khaali hai, thodi der baad try karein. Aap ke credit nahi kate.'
        : j.status === 'failed' ? ('Ban nahi saka' + (j.error ? ': ' + esc(j.error) : '') + ' — is par credit nahi kata.')
        : 'Mukammal ho gaya';
      var bar = (j.status === 'generating' || j.status === 'queued')
        ? '<div class="bar"><i style="width:' + (j.progress || 10) + '%"></i></div>' : '';
      return '<div class="job-card"><b>' + label + '</b>' + bar + '</div>';
    }).join('');

    $app.innerHTML = topbar({ back: true,
      title: '<span class="inline-edit"><input id="proj-title" value="' + esc(proj.title || '') + '" aria-label="Project ka naam">'
        + '<button class="icon-btn" data-act="save-title" title="Naam save karein">✓</button></span>',
      extra: '<button class="btn ghost small" data-act="scenebuilder">Scene banayein</button>' })
      + '<main class="page"><div class="canvas">'
      + '<div class="filterbar"><button class="chip' + (state.filter === 'all' ? ' active' : '') + '" data-act="filter" data-v="all">Sab</button>'
      + '<button class="chip' + (state.filter === 'videos' ? ' active' : '') + '" data-act="filter" data-v="videos">Videos</button>'
      + '<select id="sort-sel" aria-label="Sort karein"><option value="recent"' + (state.sort === 'recent' ? ' selected' : '') + '>Recent</option>'
      + '<option value="az"' + (state.sort === 'az' ? ' selected' : '') + '>A–Z</option>'
      + '<option value="duration"' + (state.sort === 'duration' ? ' selected' : '') + '>Duration</option></select></div>'
      + (ings ? '<h2>Ingredients</h2><div class="strip">' + ings + '</div>' : '')
      + ((p.uploads && p.uploads.length)
        ? '<h2>Meri tasveerein</h2><p class="sub">Tasveer par click karein — woh video ka start frame ban jayegi.</p><div class="strip">'
          + p.uploads.map(function (u) {
            return '<button class="ing-chip" data-act="use-upload" data-id="' + u.id + '" title="Start frame lagayein">'
              + '<img src="' + esc(u.url) + '" alt=""><span>Tasveer</span></button>';
          }).join('') + '</div>'
        : '')
      + jobCards
      + (assets.length === 0 && !jobCards && !(p.uploads && p.uploads.length)
        ? '<div class="empty">Project khaali hai — neeche prompt likhein aur video banayein</div>'
        : (assets.length ? '<div class="grid">' + tiles + '</div>' : ''))
      + '</div></main>'
      + promptBarHtml()
      + toastHtml();
    var sortSel = document.getElementById('sort-sel');
    if (sortSel) sortSel.addEventListener('change', function () { state.sort = sortSel.value; render(); });
    refreshCost();
  }

  function kindLabel(k) {
    return { character: 'Character', object: 'Object', scene: 'Scene', style: 'Style', upload: 'Tasveer' }[k] || k || '';
  }

  /* ----- prompt bar ----- */
  function promptBarHtml() {
    var out = isOutOfCredits();
    var cost = state.cost != null ? state.cost : fallbackCost();
    var banner = out
      ? '<div class="credit-banner"><span>Aap ke credit khatam ho gaye hain. Credit khareedein ya kal ka wait karein.</span>'
        + '<button class="btn small" data-act="credits">Credit khareedein</button></div>' : '';
    var frames = '';
    if (state.settings.videoType === 'frames') {
      frames = '<div class="frames-row">'
        + frameSlot('start') + '<button class="swap-btn" data-act="swap-frames" title="Start aur End badlein">⇄ Swap</button>' + frameSlot('end')
        + '</div>';
    }
    var selChips = state.selectedIngredients.map(function (g) {
      return '<button class="chip active" data-act="remove-ingredient" data-id="' + g.id + '" title="Hatayein">@' + esc(g.name) + ' ×</button>';
    }).join('');
    return '<div class="promptbar-wrap">' + banner
      + '<div class="promptbar"><div class="promptbar-inner">'
      + frames
      + '<div class="prompt-row"><textarea id="prompt-input" rows="2" placeholder="Prompt likhein, ingredients ke liye @ likhein"></textarea>'
      + '<div class="gen-col"><button class="btn" id="gen-btn" data-act="generate" ' + (out ? 'disabled' : '') + '>Banayein</button>'
      + '<span class="cost-label' + (out ? ' out' : '') + '">' + (out ? 'Credit khatam ho gaye hain' : cost + ' credit') + '</span></div></div>'
      + '<div class="prompt-hint">Prompt English mein likhein — misaal: a man walking in a park, smiling</div>'
      + '<div class="mention-list hidden" id="mention-list"></div>'
      + '<div class="prompt-tools">'
      + '<button class="tool-btn" data-act="open-ingredients">＋ Ingredients</button>'
      + '<button class="tool-btn" data-act="open-media">▣ Media</button>'
      + '<button class="tool-btn" data-act="open-settings" id="settings-pill">Video · 720p · ' + state.settings.seconds + 's · ' + esc(state.settings.aspect) + ' · x' + state.settings.outputs + '</button>'
      + selChips
      + '</div></div></div></div>';
  }
  function frameSlot(which) {
    var img = which === 'start' ? state.startImage : state.endImage;
    var label = which === 'start' ? 'Start' : 'End';
    return '<div class="frame-slot" data-act="upload-frame" data-which="' + which + '">'
      + (img ? '<img src="' + esc(img.url) + '" alt="' + label + ' frame">' : '')
      + '<span>' + label + ' — tasveer lagayein</span></div>';
  }
  function renderPromptBar() {
    // Re-render only the prompt bar region when cost changes (keep typed prompt).
    if (state.view !== 'project' || !state.project) return;
    var typed = '';
    var ta = document.getElementById('prompt-input');
    if (ta) typed = ta.value;
    var wrap = document.querySelector('.promptbar-wrap');
    if (!wrap) return;
    var tmp = document.createElement('div');
    tmp.innerHTML = promptBarHtml();
    wrap.replaceWith(tmp.firstChild);
    var ta2 = document.getElementById('prompt-input');
    if (ta2) { ta2.value = typed; bindPromptInput(); }
  }
  function bindPromptInput() {
    var ta = document.getElementById('prompt-input');
    if (!ta || ta.dataset.bound) return;
    ta.dataset.bound = '1';
    ta.addEventListener('input', function () {
      var m = ta.value.match(/@([\w\u00C0-\u024F ]*)$/);
      var list = document.getElementById('mention-list');
      if (!list) return;
      if (!m || !state.project) { list.classList.add('hidden'); return; }
      var q = (m[1] || '').toLowerCase();
      var hits = (state.project.ingredients || []).filter(function (g) {
        return g.name.toLowerCase().indexOf(q) !== -1;
      });
      if (!hits.length) { list.classList.add('hidden'); return; }
      list.innerHTML = hits.map(function (g) {
        return '<button data-act="mention-pick" data-name="' + esc(g.name) + '">@' + esc(g.name) + ' — ' + esc(kindLabel(g.kind)) + '</button>';
      }).join('');
      list.classList.remove('hidden');
    });
  }

  /* ----- settings sheet ----- */
  function openSettings() {
    var s = state.settings;
    var typeCard = function (v, label) {
      return '<button class="opt-card' + (s.videoType === v ? ' active' : '') + '" data-act="set-type" data-v="' + v + '">' + label + '</button>';
    };
    var cost = state.cost != null ? state.cost : fallbackCost();
    $modal.innerHTML = '<div class="overlay" data-act="close-modal-overlay"><div class="sheet">'
      + '<button class="close-x" data-act="close-modal">×</button><h2>Settings</h2><p class="sub">Video banane ki setting badlein.</p>'
      + '<div class="opt-group"><label>Mode</label><div class="opt-cards">'
      + '<button class="opt-card active">Video</button>'
      + '<button class="opt-card" disabled title="Jald aa raha hai">Image — jald aa raha hai</button></div></div>'
      + '<div class="opt-group"><label>Video type</label><div class="opt-cards">'
      + typeCard('text', 'Text') + typeCard('frames', 'Frames') + typeCard('ingredients', 'Ingredients') + '</div></div>'
      + '<div class="opt-group"><label>Aspect ratio</label><div class="opt-cards">'
      + '<button class="opt-card' + (s.aspect === '16:9' ? ' active' : '') + '" data-act="set-aspect" data-v="16:9">16:9</button>'
      + '<button class="opt-card' + (s.aspect === '9:16' ? ' active' : '') + '" data-act="set-aspect" data-v="9:16">9:16</button></div></div>'
      + '<div class="opt-group"><label>Length</label><div class="opt-cards">'
      + '<button class="opt-card' + (s.seconds === 4 ? ' active' : '') + '" data-act="set-seconds" data-v="4">4s</button>'
      + '<button class="opt-card' + (s.seconds === 8 ? ' active' : '') + '" data-act="set-seconds" data-v="8">8s</button></div></div>'
      + '<div class="opt-group"><label>Outputs</label><div class="opt-cards">'
      + [1, 2, 3, 4].map(function (n) {
        return '<button class="opt-card' + (s.outputs === n ? ' active' : '') + '" data-act="set-outputs" data-v="' + n + '">x' + n + '</button>';
      }).join('') + '</div></div>'
      + '<div class="opt-group"><label>Engine</label><div class="opt-cards"><button class="opt-card active">Forge Standard</button></div></div>'
      + '<div class="sheet-foot"><span>Banane mein ' + cost + ' credit lagenge'
      + (isOutOfCredits() ? ' — <b style="color:#ff8a8a">Credit khatam ho gaye hain</b>' : '')
      + ((state.credits != null && state.credits.balance < cost && !isOutOfCredits()) ? ' — <b style="color:#ff8a8a">Balance kam hai</b>' : '')
      + '</span><button class="btn" data-act="close-modal">Theek hai</button></div>'
      + '</div></div>';
  }

  /* ----- ingredients dialog ----- */
  function openIngredients() {
    var ings = state.project.ingredients || [];
    var uploadItems = (state.project.uploads || []).map(function (u) {
      return { id: u.id, name: 'Tasveer', kind: 'upload', url: u.url,
               isUpload: true };
    });
    var all = ings.concat(uploadItems);
    $modal.innerHTML = '<div class="overlay" data-act="close-modal-overlay"><div class="sheet">'
      + '<button class="close-x" data-act="close-modal">×</button><h2>Ingredients lagayein</h2>'
      + '<div class="search-row"><input id="ing-search" placeholder="Search karein…"></div>'
      + '<div class="filterbar" id="ing-filters">'
      + ['all', 'character', 'object', 'scene', 'style', 'upload'].map(function (c) {
        return '<button class="chip' + (c === 'all' ? ' active' : '') + '" data-act="ing-filter" data-v="' + c + '">' + (c === 'all' ? 'All' : c === 'upload' ? 'Uploads' : kindLabel(c)) + '</button>';
      }).join('') + '</div>'
      + '<div class="dialog-list" id="ing-list"></div>'
      + '<div class="form-row"><button class="btn ghost" data-act="upload-media-ing">Media upload karein</button>'
      + '<button class="btn" id="ing-add" data-act="ing-add" disabled>Add karein</button>'
      + '<button class="btn ghost" data-act="close-modal">Close</button></div>'
      + '</div></div>';
    var selected = null; var filter = 'all';
    var renderList = function () {
      var q = (document.getElementById('ing-search').value || '').toLowerCase();
      var list = all.filter(function (g) {
        if (filter !== 'all' && (g.kind || 'upload') !== filter) return false;
        return !q || g.name.toLowerCase().indexOf(q) !== -1;
      });
      document.getElementById('ing-list').innerHTML = list.length ? list.map(function (g) {
        return '<div class="dialog-item' + (selected === g.id ? ' selected' : '') + '" data-act="ing-pick" data-id="' + g.id + '"'
          + (g.isUpload ? ' data-upload="1"' : '') + '>'
          + (g.url ? '<img src="' + esc(g.url) + '" alt="">' : '')
          + '<div><div class="nm">' + esc(g.name) + '</div><div class="kd">' + esc(kindLabel(g.kind)) + (g.description ? ' — ' + esc(g.description) : '') + '</div></div></div>';
      }).join('') : '<p class="sub">Koi ingredient nahi mila. Pehle media upload karein ya character banayein.</p>';
      document.getElementById('ing-add').disabled = !selected;
    };
    document.getElementById('ing-search').addEventListener('input', renderList);
    document.querySelectorAll('[data-act="ing-filter"]').forEach(function (b) {
      b.addEventListener('click', function () {
        filter = b.dataset.v;
        document.querySelectorAll('#ing-filters .chip').forEach(function (c) { c.classList.remove('active'); });
        b.classList.add('active'); renderList();
      });
    });
    document.getElementById('ing-list').addEventListener('click', function (ev) {
      var item = ev.target.closest('[data-act="ing-pick"]');
      if (!item) return;
      if (item.dataset.upload) {
        var up = uploadItems.find(function (x) {
          return String(x.id) === String(item.dataset.id);
        });
        if (up) {
          setStartFrame({ id: up.id, url: up.url });
          closeModal();
          render();
        }
        return;
      }
      selected = item.dataset.id; renderList();
    });
    document.getElementById('ing-add').addEventListener('click', function () {
      var g = ings.find(function (x) { return String(x.id) === String(selected); });
      if (!g) return;
      if (!state.selectedIngredients.some(function (x) { return x.id === g.id; })) state.selectedIngredients.push(g);
      closeModal(); render();
    });
    renderList();
  }

  /* ----- media menu ----- */
  function setStartFrame(img, toastMsg) {
    // A chosen/uploaded picture must ALWAYS become the start frame and
    // switch mode to Frames. Before this, Media upload in the default
    // Ingredients mode never sent the picture to the model at all, so
    // the clip ignored the user's image (Hassan's Dec 11 clip).
    state.startImage = img;
    state.settings.videoType = 'frames';
    savePrefs();
    state.toast = toastMsg
      || 'Tasveer start frame par lag gayi hai — ab prompt likh kar Banayein dabayein.';
  }
  function openMediaMenu(anchor) {
    closeModal();
    var menu = document.createElement('div');
    menu.className = 'menu-list';
    menu.style.cssText = 'position:fixed;z-index:90;top:auto;';
    menu.innerHTML = '<button data-act="upload-image">Tasveer upload karein</button>'
      + '<button data-act="upload-video">Video upload karein</button>'
      + '<button data-act="new-character">Naya character</button>';
    document.body.appendChild(menu);
    var r = anchor.getBoundingClientRect();
    menu.style.left = Math.min(r.left, window.innerWidth - 240) + 'px';
    menu.style.bottom = (window.innerHeight - r.top + 8) + 'px';
    var close = function (ev) { if (!menu.contains(ev.target)) { menu.remove(); document.removeEventListener('click', close); } };
    setTimeout(function () { document.addEventListener('click', close); }, 0);
    menu.addEventListener('click', function (ev) {
      var act = ev.target.dataset.act;
      menu.remove();
      if (act === 'upload-image') pickUpload('image');
      else if (act === 'upload-video') pickUpload('video');
      else if (act === 'new-character') openCharacterForm();
    });
  }
  function pickUpload(kind) {
    var input = document.createElement('input');
    input.type = 'file';
    input.accept = kind === 'video' ? 'video/*' : 'image/*';
    input.onchange = function () {
      if (!input.files.length) return;
      var fd = new FormData();
      fd.append('image', input.files[0]);
      api('/api/projects/' + state.project.project.id + '/uploads', { method: 'POST', body: fd })
        .then(function (asset) {
          if (kind === 'video') {
            state.toast = 'Video upload ho gayi hai. Video-to-video jald aa raha hai — abhi is se video nahi ban sakti.';
          } else {
            setStartFrame({ id: asset.asset_id, url: asset.url },
              'Tasveer upload ho gayi hai aur start frame par lag gayi hai — ab prompt likh kar Banayein dabayein.');
          }
          loadProject(state.project.project.id);
        }).catch(showError);
    };
    input.click();
  }

  /* ----- character form ----- */
  var ARCHETYPES = [
    { name: 'The Rebel', desc: 'Aik baghi naujawan, leather jacket pehne hue, confident aur be-khauf, sheher ki galiyon mein khada hai.' },
    { name: 'The Romantic', desc: 'Aik naram dil romantic shakhs, halki muskurahat, shaam ki roshni mein, purani kitaab haath mein.' },
    { name: 'The Professional', desc: 'Aik professional shakhs, saaf sutra suit, office mein, pur-sukoon aur focused.' },
    { name: 'The Naturalist', desc: 'Aik fitrat se mohabbat karne wala shakhs, jungle ya pahadon mein, simple kapde, khamosh aur gehra.' },
    { name: 'The Eccentric', desc: 'Aik ajeeb-o-ghareeb artist, rang-birange kapde, apni duniya mein magan, studio mein kaam karta hua.' },
    { name: 'The Wildcard', desc: 'Aik ghair-mutawaqqa shakhs, hamesha kuch naya karne wala, muskurata hua, sheher ki bheed mein.' }
  ];
  function openCharacterForm() {
    var refImage = null;
    $modal.innerHTML = '<div class="overlay" data-act="close-modal-overlay"><div class="sheet">'
      + '<button class="close-x" data-act="close-modal">×</button><h2>Naya character banayein</h2>'
      + '<p class="sub">Reference tasveer aur description se character banayein — phir is ko @ se prompt mein use kar sakte hain.</p>'
      + '<div class="field"><label>Reference tasveer</label><div class="frame-slot" id="char-img-slot" style="min-height:120px"><span>Tasveer upload karein</span></div></div>'
      + '<div class="field"><label for="char-name">Character ka naam</label><input id="char-name" placeholder="e.g. Ayesha"></div>'
      + '<div class="field"><label for="char-desc">Apne character ko describe karein...</label><textarea id="char-desc" placeholder="Apne character ko describe karein..."></textarea></div>'
      + '<div class="archetypes">' + ARCHETYPES.map(function (a, i) {
        return '<button class="chip" data-act="archetype" data-i="' + i + '">' + a.name + '</button>';
      }).join('') + '</div>'
      + '<div class="error" id="char-error"></div>'
      + '<button class="btn block" id="char-save">Banayein</button>'
      + '</div></div>';
    document.getElementById('char-img-slot').addEventListener('click', function () {
      var input = document.createElement('input');
      input.type = 'file'; input.accept = 'image/*';
      input.onchange = function () {
        if (!input.files.length) return;
        var fd = new FormData(); fd.append('image', input.files[0]);
        api('/api/projects/' + state.project.project.id + '/uploads', { method: 'POST', body: fd })
          .then(function (asset) {
            refImage = asset;
            document.getElementById('char-img-slot').innerHTML = '<img src="' + esc(asset.url) + '" alt="Reference">';
          }).catch(showError);
      };
      input.click();
    });
    document.querySelectorAll('[data-act="archetype"]').forEach(function (b) {
      b.addEventListener('click', function () {
        var a = ARCHETYPES[+b.dataset.i];
        document.getElementById('char-desc').value = a.desc;
        if (!document.getElementById('char-name').value) document.getElementById('char-name').value = a.name;
      });
    });
    document.getElementById('char-save').addEventListener('click', function () {
      var name = document.getElementById('char-name').value.trim();
      var desc = document.getElementById('char-desc').value.trim();
      var errBox = document.getElementById('char-error');
      if (!name || !desc) { errBox.textContent = 'Naam aur description dono zaroori hain.'; return; }
      var fd = new FormData();
      fd.append('name', name); fd.append('kind', 'character'); fd.append('description', desc);
      if (refImage && refImage.url) fd.append('image_url', refImage.url);
      api('/api/projects/' + state.project.project.id + '/ingredients', { method: 'POST', body: fd })
        .then(function () { closeModal(); state.toast = 'Character ban gaya hai — ab @' + name + ' se use karein.'; loadProject(state.project.project.id); })
        .catch(function (err) { errBox.textContent = err.message; });
    });
  }

  /* ----- clip detail ----- */
  function loadClip(id) {
    api('/api/clips/' + id).then(function (clip) { state.clip = clip; render(); }).catch(showError);
    render();
  }
  function renderClip() {
    var c = state.clip;
    if (!c) { $app.innerHTML = topbar() + '<main class="page"><p>Clip load ho rahi hai…</p></main>'; return; }
    var hist = (c.history || []).map(function (h) {
      return '<div class="history-item"><b>' + esc(h.title || 'Version') + '</b><p>' + esc(h.prompt || '') + '</p>'
        + '<button class="btn ghost small" data-act="reuse-prompt" data-prompt="' + esc(h.prompt || '') + '">Prompt dobara use karein</button></div>';
    }).join('');
    $app.innerHTML = topbar({ back: true,
      title: '<span class="inline-edit"><input id="clip-title" value="' + esc(c.title || '') + '" aria-label="Clip ka naam">'
        + '<button class="icon-btn" data-act="save-clip-title" title="Naam save karein">✓</button></span>',
      extra: '<div class="menu"><button class="icon-btn" data-act="clip-menu" aria-label="Zyada options">⋮</button>'
        + '<div class="menu-list hidden" id="clip-menu">'
        + '<button data-act="clip-fav">' + (c.favorite ? 'Favourite hatayein' : 'Favourite karein') + '</button>'
        + '<button data-act="clip-download">Video download karein</button>'
        + '<button data-act="clip-gif">GIF download karein</button>'
        + '<button data-act="clip-delete" class="danger">Move to bin</button>'
        + '</div></div>' })
      + '<main class="page"><div class="player-wrap">'
      + (c.url ? '<video id="clip-video" src="' + esc(c.url) + '" controls loop preload="metadata" poster="' + esc(c.thumb_url || '') + '"></video>'
        : '<p style="padding:40px;text-align:center">Video abhi tayyar nahi hai.</p>')
      + '</div><div class="player-controls">'
      + '<button class="icon-btn" data-act="play-pause">▶ / ❚❚</button>'
      + '<input type="range" id="scrub" min="0" max="100" value="0" aria-label="Scrub karein">'
      + '<button class="icon-btn" data-act="loop-toggle" id="loop-btn">Loop: On</button>'
      + '<button class="icon-btn" data-act="mute-toggle" id="mute-btn">Mute</button>'
      + '<button class="icon-btn" data-act="fullscreen">Fullscreen</button>'
      + '<button class="icon-btn" data-act="clip-download">Download</button>'
      + '</div>'
      + '<div class="detail-grid">'
      + '<div class="detail-box"><h3>Asset info</h3><dl>'
      + '<dt>Banayi gayi</dt><dd>' + fmtDate(c.created_at) + '</dd>'
      + '<dt>Engine</dt><dd>Forge Standard</dd>'
      + '<dt>Aspect</dt><dd>' + esc(c.aspect || '16:9') + '</dd>'
      + '<dt>Length</dt><dd>' + (c.seconds || '') + 's</dd>'
      + '<dt>Resolution</dt><dd>720p</dd>'
      + '<dt>Cost</dt><dd>' + (c.cost != null ? c.cost + ' credit' : '—') + '</dd>'
      + '<dt>Prompt</dt><dd>' + esc(c.prompt || '') + '</dd>'
      + '</dl><br><button class="btn ghost small" data-act="reuse-prompt" data-prompt="' + esc(c.prompt || '') + '">Prompt dobara use karein</button></div>'
      + '<div class="detail-box"><h3>History</h3>' + (hist || '<p class="sub">Koi purani version nahi hai.</p>') + '</div>'
      + '</div></main>' + toastHtml();
    var v = document.getElementById('clip-video');
    var scrub = document.getElementById('scrub');
    if (v && scrub) {
      v.addEventListener('timeupdate', function () { if (v.duration) scrub.value = Math.round(v.currentTime / v.duration * 100); });
      scrub.addEventListener('input', function () { if (v.duration) v.currentTime = scrub.value / 100 * v.duration; });
    }
  }

  /* ----- scenebuilder ----- */
  function renderScenebuilder() {
    var p = state.project;
    if (!p) { $app.innerHTML = topbar() + '<main class="page"><p>Pehle project kholein.</p></main>'; return; }
    var assets = (p.assets || []).filter(function (a) { return (a.kind || 'video') === 'video'; });
    var tiles = assets.map(function (a) {
      var checked = state.sceneSelection.indexOf(a.id) !== -1;
      return '<div class="tile" style="cursor:pointer" data-act="scene-toggle" data-id="' + a.id + '">'
        + '<span class="thumb">' + (a.thumb_url ? '<img src="' + esc(a.thumb_url) + '" alt="">' : '<div class="ph">Video</div>')
        + '<span class="dur">' + fmtDur(a.seconds) + '</span></span>'
        + '<input type="checkbox" class="sel" ' + (checked ? 'checked' : '') + ' tabindex="-1">'
        + '<span class="body"><h4>' + esc(a.title || 'Video') + '</h4></span></div>';
    }).join('');
    $app.innerHTML = topbar({ back: true })
      + '<main class="page"><h1>Scene banayein</h1>'
      + '<p class="sub">10 clips tak chunein — aik file mein jor di jayengi. (' + state.sceneSelection.length + '/10)</p>'
      + '<div class="grid">' + tiles + '</div>'
      + '<div style="margin-top:20px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">'
      + '<button class="btn" data-act="scene-build" ' + (state.sceneSelection.length === 0 ? 'disabled' : '') + '>Scene banayein</button>'
      + (state.sceneResult ? '<a class="btn ghost" href="' + esc(state.sceneResult.url) + '" download>Scene download karein</a><span class="sub">Duration: ' + fmtDur(state.sceneResult.duration) + '</span>' : '')
      + '</div>' + toastHtml() + '</main>';
  }
  function pollScene(id) {
    var tick = function () {
      api('/api/scenes/' + id).then(function (s) {
        if (s.status === 'done') { state.sceneResult = s; state.toast = 'Scene tayyar hai — download karein.'; render(); }
        else if (s.status === 'failed') { state.toast = 'Scene ban nahi saki, dobara try karein.'; render(); }
        else setTimeout(tick, 5000);
      }).catch(function () { setTimeout(tick, 5000); });
    };
    setTimeout(tick, 5000);
  }

  /* ----- credits view ----- */
  function loadCreditsView() {
    refreshCredits().then(function () { render(); });
    render();
  }
  function renderCredits() {
    var c = state.credits;
    var rows = c && c.history ? c.history.map(function (h) {
      return '<tr><td>' + fmtDate(h.created_at || h.date) + '</td><td>' + esc(h.reason || h.label || '') + '</td>'
        + '<td class="' + (h.delta >= 0 ? 'pos' : 'neg') + '">' + (h.delta >= 0 ? '+' : '') + h.delta + '</td>'
        + '<td>' + (h.balance_after != null ? h.balance_after : '—') + '</td></tr>';
    }).join('') : '';
    $app.innerHTML = topbar({ back: true })
      + '<main class="page"><h1>Mere credit</h1>'
      + '<div class="detail-box"><h3>Balance</h3>'
      + '<p style="font-size:28px;font-weight:800">' + (c ? (c.unlimited ? 'Unlimited' : c.balance + ' credit') : '…') + '</p>'
      + '<p class="sub">Rozana allowance: ' + (c ? c.daily_allowance : 50) + ' credit'
      + (c && c.refresh_at ? ' · Refresh: ' + fmtDate(c.refresh_at) : '') + '</p></div>'
      + '<h2>Credit khareedein</h2>'
      + '<form id="buy-form"><div class="form-row">'
      + '<div class="field"><label for="buy-amount">Amount (credit)</label><input id="buy-amount" type="number" min="1" value="100" required></div>'
      + '<div class="field"><label for="buy-contact">Contact (email ya phone)</label><input id="buy-contact" placeholder="apna contact likhein" required></div>'
      + '<button class="btn" type="submit">Request bhejein</button></div>'
      + '<div class="notice hidden" id="buy-ok">Request bhej di gayi hai — admin approve karega.</div>'
      + '<div class="error" id="buy-error"></div></form>'
      + '<h2>History</h2>'
      + '<div class="detail-box" style="padding:0;overflow-x:auto"><table><thead><tr><th>Date</th><th>Reason</th><th>Credit</th><th>Balance</th></tr></thead>'
      + '<tbody>' + (rows || '<tr><td colspan="4">Koi history nahi hai.</td></tr>') + '</tbody></table></div></main>'
      + toastHtml();
    var form = document.getElementById('buy-form');
    if (form) form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      api('/api/credits/buy', { method: 'POST', body: {
        amount: +document.getElementById('buy-amount').value,
        contact: document.getElementById('buy-contact').value.trim()
      } }).then(function () {
        document.getElementById('buy-ok').classList.remove('hidden');
        document.getElementById('buy-error').textContent = '';
      }).catch(function (err) { document.getElementById('buy-error').textContent = err.message; });
    });
  }

  /* ----- admin view ----- */
  function loadAdmin() {
    Promise.all([api('/api/admin/users'), api('/api/admin/purchases')]).then(function (res) {
      state.adminUsers = res[0].users || res[0];
      state.adminPurchases = res[1].purchases || res[1];
      render();
    }).catch(showError);
    render();
  }
  function renderAdmin() {
    var users = (state.adminUsers || []).map(function (u) {
      return '<tr><td>' + esc(u.username) + '</td><td>' + esc(u.role || '') + '</td><td>' + (u.credits != null ? u.credits : '—') + '</td></tr>';
    }).join('');
    var buys = (state.adminPurchases || []).map(function (b) {
      return '<tr><td>' + esc(b.username || b.user || '') + '</td><td>' + esc(String(b.amount)) + '</td><td>' + esc(b.contact || '') + '</td>'
        + '<td>' + esc(b.status || 'pending') + '</td>'
        + '<td><button class="btn small" data-act="purchase-approve" data-id="' + b.id + '">Approve</button> '
        + '<button class="btn danger small" data-act="purchase-reject" data-id="' + b.id + '">Reject</button></td></tr>';
    }).join('');
    $app.innerHTML = topbar({ back: true })
      + '<main class="page"><h1>Admin panel</h1>'
      + '<h2>Users</h2><div class="detail-box" style="padding:0;overflow-x:auto"><table><thead><tr><th>Username</th><th>Role</th><th>Credit</th></tr></thead>'
      + '<tbody>' + (users || '<tr><td colspan="3">Koi user nahi.</td></tr>') + '</tbody></table></div>'
      + '<h2>Credit dein</h2><form id="grant-form"><div class="form-row">'
      + '<div class="field"><label for="grant-user">Username</label><input id="grant-user" required></div>'
      + '<div class="field"><label for="grant-amount">Amount</label><input id="grant-amount" type="number" min="1" required></div>'
      + '<button class="btn" type="submit">Grant karein</button></div><div class="error" id="grant-error"></div>'
      + '<div class="notice hidden" id="grant-ok">Credit de diye gaye hain.</div></form>'
      + '<h2>Purchase requests</h2><div class="detail-box" style="padding:0;overflow-x:auto"><table><thead><tr><th>User</th><th>Amount</th><th>Contact</th><th>Status</th><th>Action</th></tr></thead>'
      + '<tbody>' + (buys || '<tr><td colspan="5">Koi request nahi.</td></tr>') + '</tbody></table></div></main>'
      + toastHtml();
    var form = document.getElementById('grant-form');
    if (form) form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      api('/api/admin/credits/grant', { method: 'POST', body: {
        username: document.getElementById('grant-user').value.trim(),
        amount: +document.getElementById('grant-amount').value
      } }).then(function () {
        document.getElementById('grant-ok').classList.remove('hidden');
        document.getElementById('grant-error').textContent = '';
        loadAdmin();
      }).catch(function (err) { document.getElementById('grant-error').textContent = err.message; });
    });
  }

  /* ----- render dispatcher ----- */
  function toastHtml() {
    if (!state.toast) return '';
    // Non-consuming: a toast survives re-renders (loadProject renders
    // twice) and auto-clears after ~4.5s. Previously the first render
    // ate it, so upload confirmations flashed invisibly.
    var now = Date.now();
    if (state._toastMsg !== state.toast) {
      state._toastMsg = state.toast;
      state._toastUntil = now + 4500;
      setTimeout(function () {
        if (state._toastMsg === state.toast
            && Date.now() >= state._toastUntil) {
          state.toast = null; state._toastMsg = null; render();
        }
      }, 4600);
    }
    if (now > state._toastUntil) return '';
    return '<div style="position:fixed;left:50%;bottom:110px;transform:translateX(-50%);z-index:100;background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:12px 18px;max-width:90vw;box-shadow:0 12px 32px rgba(0,0,0,.6)">' + esc(state.toast) + '</div>';
  }
  function render() {
    if (!state.me) { renderAuth(); return; }
    if (state.view === 'home') renderHome();
    else if (state.view === 'project') renderProject();
    else if (state.view === 'clip') renderClip();
    else if (state.view === 'credits') renderCredits();
    else if (state.view === 'admin') renderAdmin();
    else if (state.view === 'scenebuilder') renderScenebuilder();
    else renderHome();
  }
  function closeModal() { $modal.innerHTML = ''; }

  /* ----- generation ----- */
  function doGenerate() {
    var ta = document.getElementById('prompt-input');
    var prompt = ta ? ta.value.trim() : '';
    if (!prompt) { state.toast = 'Pehle prompt likhein.'; render(); return; }
    var body = {
      prompt: prompt,
      // A set start frame means Frames generation, whatever mode the
      // settings last had — the picture must reach the model.
      mode: state.startImage ? 'frames' : modeForCost(),
      aspect: state.settings.aspect,
      seconds: state.settings.seconds,
      outputs: state.settings.outputs,
      ingredient_ids: state.selectedIngredients.map(function (g) { return g.id; })
    };
    // Safety: always send frame images when set, regardless of mode.
    if (state.startImage) body.start_image_id = state.startImage.id || state.startImage.asset_id;
    if (state.endImage) body.end_image_id = state.endImage.id || state.endImage.asset_id;
    var pid = state.project.project.id;
    api('/api/projects/' + pid + '/generate', { method: 'POST', body: body })
      .then(function (res) {
        state.jobs[res.job_id] = { status: 'queued', progress: 0 };
        state.toast = 'Video ban raha hai…';
        render();
        pollJob(pid, res.job_id);
      }).catch(function (err) {
        if (err.status === 402) { state.toast = 'Credit khatam ho gaye hain. Credit khareedein ya kal ka wait karein.'; refreshCredits(); render(); }
        else showError(err);
      });
  }
  function pollJob(pid, jobId) {
    var tick = function () {
      api('/api/projects/' + pid + '/jobs/' + jobId).then(function (job) {
        state.jobs[jobId] = job;
        if (job.status === 'done') {
          delete state.jobs[jobId];
          refreshCredits();
          loadProject(pid);
          state.toast = 'Video tayyar hai!';
        } else if (job.status === 'pool_busy') {
          state.toast = 'GPU pool busy hai — free GPU pool khaali hai, thodi der baad try karein. Aap ke credit nahi kate.';
          render();
        } else if (job.status === 'failed') {
          state.toast = 'Video ban nahi saka' + (job.error ? ': ' + job.error : '') + ' — is par credit nahi kata.';
          render();
        } else {
          render();
          setTimeout(tick, 5000);
        }
      }).catch(function () { setTimeout(tick, 5000); });
    };
    setTimeout(tick, 5000);
  }

  /* ----- global click handling ----- */
  document.addEventListener('click', function (ev) {
    var el = ev.target.closest('[data-act]');
    if (!el) {
      var menu = document.getElementById('top-menu');
      if (menu && !ev.target.closest('.menu')) menu.classList.add('hidden');
      return;
    }
    var act = el.dataset.act;
    var id = el.dataset.id;

    if (act === 'menu') {
      var m = document.getElementById('top-menu');
      if (m) m.classList.toggle('hidden');
      return;
    }
    if (act === 'logout') {
      api('/api/auth/logout', { method: 'POST' }).finally(function () {
        state.me = null; state.credits = null; state.project = null; go('home');
      });
      return;
    }
    if (act === 'credits') { go('credits'); return; }
    if (act === 'admin') { go('admin'); return; }
    if (act === 'back') {
      if (state.view === 'clip' && state.clip) { go('project', state.clip.project_id); return; }
      if (state.view === 'scenebuilder' && state.project) { go('project', state.project.project.id); return; }
      go('home'); return;
    }
    if (act === 'new-project') {
      api('/api/projects', { method: 'POST', body: {} }).then(function (p) {
        go('project', p.id || (p.project && p.project.id));
      }).catch(showError);
      return;
    }
    if (act === 'open-project') { go('project', id); return; }
    if (act === 'rename-project') {
      var name = prompt('Naya naam likhein:', el.dataset.title || '');
      if (name == null) return;
      api('/api/projects/' + id, { method: 'PATCH', body: { title: name.trim() } })
        .then(loadHome).catch(showError);
      return;
    }
    if (act === 'delete-project') {
      if (!confirm('Project delete kar dein? Ye wapas nahi aayega.')) return;
      api('/api/projects/' + id, { method: 'DELETE' }).then(loadHome).catch(showError);
      return;
    }
    if (act === 'save-title') {
      var t = document.getElementById('proj-title');
      if (!t || !state.project) return;
      api('/api/projects/' + state.project.project.id, { method: 'PATCH', body: { title: t.value.trim() } })
        .then(function () { state.toast = 'Naam save ho gaya.'; loadProject(state.project.project.id); }).catch(showError);
      return;
    }
    if (act === 'filter') { state.filter = el.dataset.v; render(); return; }
    if (act === 'open-clip') { go('clip', id); return; }
    if (act === 'open-settings') { openSettings(); return; }
    if (act === 'open-ingredients') { openIngredients(); return; }
    if (act === 'open-media') { openMediaMenu(el); return; }
    if (act === 'close-modal') { closeModal(); return; }
    if (act === 'close-modal-overlay') {
      // Only the backdrop itself closes; clicks inside the sheet bubble
      // here with target != overlay and must reach their own buttons.
      if (ev.target === el) closeModal();
      return;
    }
    if (act === 'set-type') { state.settings.videoType = el.dataset.v; savePrefs(); openSettings(); renderPromptBar(); refreshCost(); return; }
    if (act === 'set-aspect') { state.settings.aspect = el.dataset.v; savePrefs(); openSettings(); renderPromptBar(); return; }
    if (act === 'set-seconds') { state.settings.seconds = +el.dataset.v; savePrefs(); openSettings(); renderPromptBar(); refreshCost(); return; }
    if (act === 'set-outputs') { state.settings.outputs = +el.dataset.v; savePrefs(); openSettings(); renderPromptBar(); refreshCost(); return; }
    if (act === 'generate') { doGenerate(); return; }
    if (act === 'remove-ingredient') {
      state.selectedIngredients = state.selectedIngredients.filter(function (g) { return String(g.id) !== String(id); });
      render(); return;
    }
    if (act === 'mention-pick') {
      var ta = document.getElementById('prompt-input');
      var list = document.getElementById('mention-list');
      if (ta) ta.value = ta.value.replace(/@[\w\u00C0-\u024F ]*$/, '@' + el.dataset.name + ' ');
      if (list) list.classList.add('hidden');
      ta.focus(); return;
    }
    if (act === 'upload-frame') {
      var which = el.dataset.which;
      var input = document.createElement('input');
      input.type = 'file'; input.accept = 'image/*';
      input.onchange = function () {
        if (!input.files.length) return;
        var fd = new FormData(); fd.append('image', input.files[0]);
        api('/api/projects/' + state.project.project.id + '/uploads', { method: 'POST', body: fd })
          .then(function (asset) {
            if (which === 'start') {
              setStartFrame({ id: asset.asset_id, url: asset.url });
            } else {
              state.endImage = { id: asset.asset_id, url: asset.url };
              state.settings.videoType = 'frames'; savePrefs();
              state.toast = 'Tasveer end frame par lag gayi hai.';
            }
            render();
          }).catch(showError);
      };
      input.click(); return;
    }
    if (act === 'swap-frames') {
      var tmp = state.startImage; state.startImage = state.endImage; state.endImage = tmp; render(); return;
    }
    if (act === 'upload-media-ing') { closeModal(); pickUpload('image'); return; }
    if (act === 'use-upload') {
      var up = ((state.project && state.project.uploads) || [])
        .find(function (u) { return String(u.id) === String(id); });
      if (up) {
        setStartFrame({ id: up.id, url: up.url });
        render();
      }
      return;
    }
    if (act === 'ing-add') { return; } // handled by its own listener
    if (act === 'scenebuilder') { go('scenebuilder'); return; }
    if (act === 'scene-toggle') {
      var idx = state.sceneSelection.indexOf(id);
      if (idx === -1) {
        if (state.sceneSelection.length >= 10) { state.toast = 'Scene mein zyada se zyada 10 clips ho sakte hain.'; render(); return; }
        state.sceneSelection.push(id);
      } else state.sceneSelection.splice(idx, 1);
      render(); return;
    }
    if (act === 'scene-build') {
      api('/api/scenes', { method: 'POST', body: { project_id: state.project.project.id, clip_ids: state.sceneSelection } })
        .then(function (res) {
          state.toast = 'Scene ban rahi hai…';
          render();
          pollScene(res.scene_id || res.id);
        }).catch(showError);
      return;
    }
    if (act === 'save-clip-title') {
      var ct = document.getElementById('clip-title');
      if (!ct || !state.clip) return;
      api('/api/clips/' + state.clip.id, { method: 'PATCH', body: { title: ct.value.trim() } })
        .then(function () { state.toast = 'Naam save ho gaya.'; loadClip(state.clip.id); }).catch(showError);
      return;
    }
    if (act === 'clip-menu') {
      var cm = document.getElementById('clip-menu');
      if (cm) cm.classList.toggle('hidden');
      return;
    }
    if (act === 'clip-fav') {
      api('/api/clips/' + state.clip.id + '/favorite', { method: 'POST', body: { favorite: !state.clip.favorite } })
        .then(function () { loadClip(state.clip.id); }).catch(showError);
      return;
    }
    if (act === 'clip-download') {
      if (state.clip.url) { var a = document.createElement('a'); a.href = state.clip.url; a.download = ''; a.click(); }
      return;
    }
    if (act === 'clip-gif') {
      fetch('/api/clips/' + state.clip.id + '/gif', { credentials: 'same-origin' }).then(function (res) {
        if (res.status === 404) { state.toast = 'GIF jald aa raha hai'; render(); return; }
        if (!res.ok) throw new Error('GIF download nahi ho saka');
        return res.blob();
      }).then(function (blob) {
        if (!blob) return;
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a'); a.href = url; a.download = (state.clip.title || 'clip') + '.gif'; a.click();
        setTimeout(function () { URL.revokeObjectURL(url); }, 5000);
      }).catch(function () { state.toast = 'GIF jald aa raha hai'; render(); });
      return;
    }
    if (act === 'clip-delete') {
      if (!confirm('Clip bin mein move kar dein?')) return;
      api('/api/clips/' + state.clip.id, { method: 'DELETE' })
        .then(function () { go('project', state.clip.project_id); }).catch(showError);
      return;
    }
    if (act === 'reuse-prompt') {
      var prompt = el.dataset.prompt || '';
      api('/api/clips/' + state.clip.id + '/reuse', { method: 'POST', body: {} })
        .then(function (res) { prompt = res.prompt || prompt; })
        .catch(function () {})
        .finally(function () {
          var pid = state.clip.project_id;
          go('project', pid);
          setTimeout(function () {
            var ta2 = document.getElementById('prompt-input');
            if (ta2) { ta2.value = prompt; ta2.focus(); }
          }, 300);
        });
      return;
    }
    if (act === 'play-pause') {
      var v = document.getElementById('clip-video');
      if (v) { if (v.paused) v.play(); else v.pause(); }
      return;
    }
    if (act === 'loop-toggle') {
      var v2 = document.getElementById('clip-video');
      if (v2) { v2.loop = !v2.loop; el.textContent = 'Loop: ' + (v2.loop ? 'On' : 'Off'); }
      return;
    }
    if (act === 'mute-toggle') {
      var v3 = document.getElementById('clip-video');
      if (v3) { v3.muted = !v3.muted; el.textContent = v3.muted ? 'Unmute' : 'Mute'; }
      return;
    }
    if (act === 'fullscreen') {
      var v4 = document.getElementById('clip-video');
      if (v4 && v4.requestFullscreen) v4.requestFullscreen();
      return;
    }
    if (act === 'purchase-approve' || act === 'purchase-reject') {
      var verb = act === 'purchase-approve' ? 'approve' : 'reject';
      api('/api/admin/purchases/' + id + '/' + verb, { method: 'POST' })
        .then(function () { loadAdmin(); }).catch(showError);
      return;
    }
  });

  /* prompt input binding after each render of project view */
  var observer = new MutationObserver(function () { bindPromptInput(); });
  observer.observe($app, { childList: true, subtree: true });

  /* ---------------- boot ---------------- */
  refreshMe().then(function () {
    refreshCredits();
    go('home');
  }).catch(function (err) {
    if (err.status === 401) { state.me = null; renderAuth(); }
    else { state.me = null; renderAuth(); }
  });
})();

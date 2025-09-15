// Load the partial and then init behavior
document.addEventListener('DOMContentLoaded', async () => {
  const mount = document.getElementById('app-header');
  if (!mount) return;

  // 🔁 Adjust this path if your folder layout is different
  const res = await fetch('/partials/header.html').catch(()=>null);
  if (!res || !res.ok) {
    console.warn('Header include not found at /partials/header.html');
    // Fallback: create a simple header
    mount.innerHTML = createFallbackHeader();
    initHeaderA11y(mount);
    return;
  }
  mount.innerHTML = await res.text();
  initHeaderA11y(mount);
});

function createFallbackHeader() {
  return `
    <header class="site-header" role="banner">
      <div class="container header-container">
        <a class="logo" href="/">
          <span class="logo-icon"><i class="fa-solid fa-cricket-bat-ball"></i></span>
          <span class="logo-text">
            <h1>Cricket Exchange</h1>
            <span>THE FUTURE OF CRICKET</span>
          </span>
        </a>
        <button class="menu-toggle" aria-controls="mainnav" aria-expanded="false" aria-label="Open menu">
          <i class="fas fa-bars"></i>
        </button>
        <nav id="mainnav" class="nav-main" role="navigation" aria-label="Primary">
          <a class="nav-link" href="/"><i class="fas fa-home"></i> Home</a>
          <a class="nav-link" href="/live"><i class="fas fa-bolt"></i> Live</a>
          <a class="nav-link" href="/upcoming"><i class="fas fa-calendar"></i> Upcoming</a>
          <a class="nav-link" href="/previous"><i class="fas fa-rotate-left"></i> Previous</a>
          <a class="nav-link" href="/tournaments"><i class="fas fa-trophy"></i> Tournaments</a>
          <a class="nav-link nav-link--disabled" href="#" aria-disabled="true" tabindex="-1" title="Coming soon">
            <i class="fas fa-chart-line"></i> Analytics
          </a>
        </nav>
        <div class="user-actions">
          <button class="action-btn" id="search-toggle" aria-label="Search"><i class="fas fa-magnifying-glass"></i></button>
          <button class="action-btn" aria-label="Notifications">
            <i class="fas fa-bell"></i><span class="notification-badge">5</span>
          </button>
          <button class="action-btn" id="themeToggle" aria-label="Toggle Theme" title="Toggle Dark/Light Mode">
            <i class="fas fa-moon"></i>
          </button>
          <button class="action-btn" aria-label="Profile"><i class="fas fa-user"></i></button>
        </div>
      </div>
    </header>

    <!-- Search Modal -->
    <div id="search-modal" class="search-modal" style="display: none;">
      <div class="search-modal-content">
        <div class="search-header">
          <input type="text" id="search-input" placeholder="Search teams, series, or matches..." autocomplete="off">
          <button id="search-close" class="search-close" aria-label="Close search">&times;</button>
        </div>
        <div id="search-results" class="search-results">
          <div class="search-placeholder">Start typing to search...</div>
        </div>
      </div>
    </div>
    <style>
      .site-header{background: rgba(10,30,45,.95);backdrop-filter: blur(10px);border-bottom:1px solid var(--card-border,rgba(255,255,255,.15));position:sticky;top:0;z-index:1000}
      .header-container{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:12px 0}
      .logo{display:flex;align-items:center;gap:12px;text-decoration:none;color:inherit}
      .logo-icon{width:36px;height:36px;border-radius:50%;background:var(--accent,#ff6b35);display:flex;align-items:center;justify-content:center;color:#fff}
      .logo-text h1{font:800 24px/1 'Montserrat',sans-serif;background:linear-gradient(90deg,#ff9a9e,#fad0c4);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
      .logo-text span{font-size:11px;letter-spacing:1px;opacity:.8}
      .nav-main{display:flex;flex-wrap:wrap;gap:8px}
      .nav-link{padding:10px 14px;border-radius:8px;text-decoration:none;color:var(--light,#f0f6ff);display:inline-flex;align-items:center;gap:8px;border:1px solid var(--card-border,rgba(255,255,255,.12));background:rgba(255,255,255,.06)}
      .nav-link:hover,.nav-link.active{color:var(--accent,#ff6b35);border-color:rgba(255,107,53,.35)}
      .nav-link--disabled{opacity:.55;pointer-events:none}
      .user-actions{display:flex;gap:10px;margin-left:auto}
      .action-btn{width:40px;height:40px;border-radius:50%;background:rgba(255,255,255,.06);border:1px solid var(--card-border,rgba(255,255,255,.12));display:flex;align-items:center;justify-content:center;position:relative}
      .notification-badge{position:absolute;right:0;top:0;transform:translate(25%,-35%);background:#e74c3c;color:#fff;border-radius:999px;min-width:18px;height:18px;display:flex;align-items:center;justify-content:center;font-size:10px}
      .menu-toggle{display:none;border:1px solid var(--card-border,rgba(255,255,255,.12));background:rgba(255,255,255,.06);color:inherit;border-radius:10px;padding:8px 12px;cursor:pointer}
      .menu-toggle i{font-size:18px}
      a:focus-visible, button:focus-visible { outline:2px solid var(--accent,#ff6b35); outline-offset:2px; }
      @media (max-width:768px){
        .menu-toggle{display:inline-flex;align-items:center}
        .nav-main{display:none;flex-direction:column;width:100%}
        .nav-main.open{display:flex}
      }

      /* Search Modal */
      .search-modal{position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.8);z-index:2000;display:flex;align-items:flex-start;justify-content:center;padding-top:100px}
      .search-modal-content{background:var(--card-bg,rgba(12,35,50,0.95));border:1px solid var(--card-border,rgba(255,255,255,0.15));border-radius:12px;width:90%;max-width:600px;max-height:70vh;overflow:hidden;backdrop-filter:blur(10px)}
      .search-header{display:flex;align-items:center;padding:16px;border-bottom:1px solid var(--card-border,rgba(255,255,255,0.15))}
      .search-header input{flex:1;background:transparent;border:none;color:var(--light,#f0f6ff);font-size:16px;outline:none;padding:8px 0}
      .search-header input::placeholder{color:rgba(255,255,255,0.6)}
      .search-close{background:none;border:none;color:var(--light,#f0f6ff);font-size:24px;cursor:pointer;padding:0;width:32px;height:32px;display:flex;align-items:center;justify-content:center;border-radius:50%;transition:background 0.2s}
      .search-close:hover{background:rgba(255,255,255,0.1)}
      .search-results{max-height:400px;overflow-y:auto;padding:8px 0}
      .search-result{display:block;padding:12px 16px;color:var(--light,#f0f6ff);text-decoration:none;border-bottom:1px solid rgba(255,255,255,0.05);transition:background 0.2s}
      .search-result:hover{background:rgba(255,255,255,0.05)}
      .search-result-title{font-weight:600;margin-bottom:4px}
      .search-result-meta{font-size:14px;opacity:0.7}
      .search-placeholder{text-align:center;padding:40px 20px;color:rgba(255,255,255,0.6);font-style:italic}
      .search-loading{text-align:center;padding:20px;color:var(--accent,#ff6b35)}
    </style>
  `;
}

function initHeaderA11y(root){
  const toggle = root.querySelector('.menu-toggle');
  const nav = root.querySelector('#mainnav');
  if (!toggle || !nav) return;

  // highlight active link
  const path = (location.pathname || '/').replace(/\/+$/,'') || '/';
  root.querySelectorAll('.nav-link').forEach(a=>{
    const href = a.getAttribute('href');
    if (!href || a.classList.contains('nav-link--disabled')) return;
    if ((href === '/' && path === '/') || (href !== '/' && path.startsWith(href))) {
      a.classList.add('active');
    }
  });

  // focusable helper
  const getFocusable = (c)=>[...c.querySelectorAll('a[href],button:not([disabled]),[tabindex]:not([tabindex="-1"]),input,select,textarea')].filter(el=>!el.hasAttribute('disabled'));

  // open/close
  const setOpen = (open)=>{
    nav.classList.toggle('open', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    if (open){
      const f = getFocusable(nav);
      (f[0]||nav).focus();
      document.addEventListener('keydown', trap, true);
    } else {
      document.removeEventListener('keydown', trap, true);
      toggle.focus();
    }
  };

  // focus trap + ESC
  const trap = (e)=>{
    if (!nav.classList.contains('open')) return;
    if (e.key === 'Escape'){ setOpen(false); return; }
    if (e.key !== 'Tab') return;

    const f = getFocusable(nav);
    if (!f.length) return;
    const first = f[0], last = f[f.length-1];

    if (e.shiftKey && document.activeElement === first){ e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last){ e.preventDefault(); first.focus(); }
  };

  toggle.addEventListener('click', ()=> setOpen(!nav.classList.contains('open')));

  // click outside closes
  document.addEventListener('click', (e)=>{
    if (!nav.classList.contains('open')) return;
    if (root.contains(e.target)) return; // inside header
    setOpen(false);
  });

  // if viewport grows past mobile, ensure menu is closed
  const mq = window.matchMedia('(min-width:769px)');
  mq.addEventListener('change', e=>{ if (e.matches) setOpen(false); });

  // Search functionality
  initSearch(root);
  
  // Theme functionality
  initTheme(root);
}

function initSearch(root) {
  const searchToggle = root.querySelector('#search-toggle');
  const searchModal = document.getElementById('search-modal');
  const searchInput = document.getElementById('search-input');
  const searchClose = document.getElementById('search-close');
  const searchResults = document.getElementById('search-results');
  
  if (!searchToggle || !searchModal || !searchInput) return;

  let searchTimeout;

  // Open search modal
  searchToggle.addEventListener('click', () => {
    searchModal.style.display = 'flex';
    searchInput.focus();
  });

  // Close search modal
  searchClose.addEventListener('click', closeSearch);
  searchModal.addEventListener('click', (e) => {
    if (e.target === searchModal) closeSearch();
  });

  // Close on Escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && searchModal.style.display === 'flex') {
      closeSearch();
    }
  });

  // Search as user types
  searchInput.addEventListener('input', (e) => {
    const query = e.target.value.trim();
    
    clearTimeout(searchTimeout);
    
    if (query.length < 2) {
      searchResults.innerHTML = '<div class="search-placeholder">Start typing to search...</div>';
      return;
    }

    searchResults.innerHTML = '<div class="search-loading">Searching...</div>';
    
    searchTimeout = setTimeout(() => {
      performSearch(query);
    }, 300);
  });

  function closeSearch() {
    searchModal.style.display = 'none';
    searchInput.value = '';
    searchResults.innerHTML = '<div class="search-placeholder">Start typing to search...</div>';
  }

  async function performSearch(query) {
    try {
      const response = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
      const data = await response.json();
      
      if (data.results && data.results.length > 0) {
        searchResults.innerHTML = data.results.map(result => `
          <a href="${result.url}" class="search-result" onclick="closeSearch()">
            <div class="search-result-title">${escapeHtml(result.title)}</div>
            <div class="search-result-meta">
              ${result.type === 'tournament' ? 'Tournament' : 'Match'}
              ${result.teams ? ` • ${escapeHtml(result.teams)}` : ''}
            </div>
          </a>
        `).join('');
      } else {
        searchResults.innerHTML = '<div class="search-placeholder">No results found</div>';
      }
    } catch (error) {
      console.error('Search error:', error);
      searchResults.innerHTML = '<div class="search-placeholder">Search failed. Please try again.</div>';
    }
  }

  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
}

function initTheme(root) {
  // Skip if theme is already initialized by header.html
  if (window.themeInitialized) {
    console.log('Theme already initialized by header.html');
    return;
  }
  
  const themeToggle = root.querySelector('#themeToggle');
  if (!themeToggle) {
    console.warn('Theme toggle button not found in fallback header');
    return;
  }

  // Initialize theme on page load
  const savedTheme = localStorage.getItem('cricketTheme') || 'dark';
  if (savedTheme === 'light') {
    document.body.classList.add('light-theme');
  }
  updateThemeToggleButton(savedTheme);

  // Theme toggle functionality
  themeToggle.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    
    const isLight = document.body.classList.contains('light-theme');
    document.body.classList.toggle('light-theme');
    
    const newTheme = isLight ? 'dark' : 'light';
    
    console.log('Theme changed to:', newTheme);
    
    // Save theme preference locally
    localStorage.setItem('cricketTheme', newTheme);
    
    // Sync with backend
    syncThemeWithBackend(newTheme);
    
    // Update theme toggle button
    updateThemeToggleButton(newTheme);
  });

  async function syncThemeWithBackend(theme) {
    try {
      const response = await fetch('/api/theme', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ theme: theme })
      });
      if (!response.ok) {
        console.warn('Theme sync failed:', response.status);
      }
    } catch (error) {
      console.log('Theme sync with backend failed:', error);
    }
  }

  function updateThemeToggleButton(theme) {
    const icon = themeToggle.querySelector('i');
    if (icon) {
      if (theme === 'light') {
        icon.className = 'fas fa-sun';
        themeToggle.setAttribute('aria-label', 'Switch to Dark Mode');
        themeToggle.title = 'Switch to Dark Mode';
      } else {
        icon.className = 'fas fa-moon';
        themeToggle.setAttribute('aria-label', 'Switch to Light Mode');
        themeToggle.title = 'Switch to Light Mode';
      }
    }
  }
}

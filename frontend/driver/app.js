/**
 * ChargeSpot Driver Mobile App (SASCO-Inspired Arabic RTL PWA)
 * Implements US-01..02, US-04..06, US-12..17, US-19..25
 */
(function () {
  const {
    createApiClient,
    showToast,
    formatDateTime,
    formatTimeOnly,
    getTimePeriod,
    formatSAR,
    statusBadge,
    escapeHtml,
    STATUS_AR,
    END_REASON_AR,
  } = window.ChargeSpotShared;

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/driver/sw.js').catch(() => {});
  }

  const api = createApiClient('chargespot_driver_token');

  const state = {
    driver: null,
    selectedVehicleId: null,
    screen: 'home',
    bookingsSubTab: 'active',
    stationsFilter: {
      q: '',
      connectorType: '',
      chargingType: '',
      maxPrice: '',
      maxDistanceKm: '',
      availableOnly: false,
      compatibleOnly: false,
    },
    activeSession: null,
    history: { summary: { totalReservations: 0, totalSessions: 0, totalEnergyKWh: 0, totalPaid: 0 }, reservations: [], sessions: [] },
    pollTimer: null,
  };

  // --- Bottom Sheet Helpers ---
  const sheetBackdrop = document.getElementById('sheet-backdrop');
  const sheetTitle = document.getElementById('sheet-title');
  const sheetBody = document.getElementById('sheet-body');

  function openSheet(title, html) {
    sheetTitle.textContent = title;
    sheetBody.innerHTML = html;
    sheetBackdrop.classList.remove('hidden');
  }
  function closeSheet() {
    sheetBackdrop.classList.add('hidden');
    sheetBody.innerHTML = '';
  }
  document.getElementById('sheet-close-btn').onclick = closeSheet;
  sheetBackdrop.addEventListener('click', (e) => {
    if (e.target === sheetBackdrop) closeSheet();
  });

  // --- Auth Tabs & Handlers (US-01, US-02) ---
  const authView = document.getElementById('driver-auth-view');
  const mainApp = document.getElementById('driver-main-app');
  const loginForm = document.getElementById('driver-login-form');
  const registerForm = document.getElementById('driver-register-form');
  const tabLogin = document.getElementById('auth-tab-login');
  const tabRegister = document.getElementById('auth-tab-register');

  tabLogin.onclick = () => {
    tabLogin.classList.add('active');
    tabRegister.classList.remove('active');
    loginForm.classList.remove('hidden');
    registerForm.classList.add('hidden');
  };
  tabRegister.onclick = () => {
    tabRegister.classList.add('active');
    tabLogin.classList.remove('active');
    registerForm.classList.remove('hidden');
    loginForm.classList.add('hidden');
  };

  loginForm.onsubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await api.request('/api/auth/login', {
        method: 'POST',
        body: {
          email: document.getElementById('login-email').value.trim(),
          password: document.getElementById('login-password').value,
        },
      });
      api.setToken(res.token);
      showToast(`أهلاً بك ${res.driver.name}`, 'success');
      await bootstrapApp();
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  registerForm.onsubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await api.request('/api/auth/register', {
        method: 'POST',
        body: {
          name: document.getElementById('reg-name').value.trim(),
          email: document.getElementById('reg-email').value.trim(),
          phone: document.getElementById('reg-phone').value.trim(),
          password: document.getElementById('reg-password').value,
        },
      });
      api.setToken(res.token);
      showToast('تم إنشاء حسابك بنجاح! أضف سيارتك الكهربائية للبدء', 'success');
      await bootstrapApp();
      openVehicleModal();
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  function getActiveVehicle() {
    const vehicles = state.driver?.vehicles || [];
    if (!vehicles.length) return null;
    return vehicles.find((v) => v.vehicleId === state.selectedVehicleId) || vehicles[0];
  }

  async function refreshCoreData() {
    const [profile, activeSessRes, history] = await Promise.all([
      api.request('/api/driver/profile'),
      api.request('/api/sessions/active'),
      api.request('/api/driver/history'),
    ]);
    state.driver = profile;
    state.activeSession = activeSessRes.session;
    state.history = history;
    if (!state.selectedVehicleId && profile.vehicles?.length) {
      state.selectedVehicleId = profile.vehicles[0].vehicleId;
    }
  }

  async function bootstrapApp() {
    try {
      await refreshCoreData();
      authView.classList.add('hidden');
      mainApp.classList.remove('hidden');
      await renderScreen();
      startLivePolling();
    } catch (err) {
      api.setToken(null);
      mainApp.classList.add('hidden');
      authView.classList.remove('hidden');
    }
  }

  function startLivePolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(async () => {
      if (!api.getToken()) return;
      if (state.screen === 'checkin' && state.activeSession) {
        try {
          const prevStatus = state.activeSession.status;
          await refreshCoreData();
          if (prevStatus === 'Active' && !state.activeSession) {
            showToast('⚡ انتهت جلسة الشحن تلقائياً! يمكنك مراجعة الفاتورة والدفع الآن', 'success');
          }
          renderScreen();
        } catch {}
      }
    }, 4500);
  }

  // --- Bottom Nav & Quick Services Bottom Sheet (SASCO 3-Option Popup) ---
  document.getElementById('driver-bottom-nav').addEventListener('click', (e) => {
    const btn = e.target.closest('.bnav-item');
    if (!btn) return;
    navigateTo(btn.dataset.screen);
  });

  function navigateTo(screen) {
    state.screen = screen;
    document.querySelectorAll('#driver-bottom-nav .bnav-item').forEach((b) => {
      b.classList.toggle('active', b.dataset.screen === screen);
    });
    renderScreen();
  }

  document.getElementById('quick-services-fab').onclick = () => {
    openSheet(
      'خدمات ChargeSpot السريعة',
      `
      <button class="sheet-option" id="qs-opt-1">
        <span class="menu-icon">🔍</span>
        <div>
          <div style="font-weight:700">أقرب شاحن متوافق مع سيارتي</div>
          <div style="font-size:12px;color:var(--text-muted)">فلترة تلقائية حسب مقبض سيارتك وتوفر الشواحن الآن</div>
        </div>
      </button>
      <button class="sheet-option" id="qs-opt-2">
        <span class="menu-icon">⚡</span>
        <div>
          <div style="font-weight:700">بدء الشحن (Check-in) أو متابعة الجلسة</div>
          <div style="font-size:12px;color:var(--text-muted)">امسح رمز الشاحن أو اختر حجزك المؤكد فوراً</div>
        </div>
      </button>
      <button class="sheet-option" id="qs-opt-3">
        <span class="menu-icon">🚗</span>
        <div>
          <div style="font-weight:700">إضافة أو تبديل سيارتي الكهربائية</div>
          <div style="font-size:12px;color:var(--text-muted)">إدارة نوع المقبض (CCS2 / Type2 / CHAdeMO) وسعة البطارية</div>
        </div>
      </button>
      `
    );
    document.getElementById('qs-opt-1').onclick = () => {
      closeSheet();
      state.stationsFilter.compatibleOnly = true;
      state.stationsFilter.availableOnly = true;
      navigateTo('stations');
    };
    document.getElementById('qs-opt-2').onclick = () => {
      closeSheet();
      navigateTo('checkin');
    };
    document.getElementById('qs-opt-3').onclick = () => {
      closeSheet();
      openVehiclesManagerSheet();
    };
  };

  async function renderScreen() {
    const el = document.getElementById('screen-content');
    try {
      await refreshCoreData();
      if (state.screen === 'home') await renderHome(el);
      else if (state.screen === 'stations') await renderStations(el);
      else if (state.screen === 'checkin') await renderCheckin(el);
      else if (state.screen === 'bookings') await renderBookings(el);
      else if (state.screen === 'more') await renderMore(el);
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  // ==================== 1. HOME SCREEN (SASCO-Inspired Two-Part Home) ====================
  async function renderHome(el) {
    const veh = getActiveVehicle();
    const stationsData = await api.request('/api/stations/search?lat=24.8129&lng=46.7014');
    const totalAvail = stationsData.stations.reduce((acc, s) => acc + s.availableChargers, 0);
    const confirmedBooking = state.history.reservations.find((r) => r.status === 'Confirmed' && !r.sessionId);
    const unpaidSession = state.history.sessions.find((s) => s.status === 'Completed' && !s.isPaid);
    const sum = state.history.summary;

    el.innerHTML = `
      <div class="sasco-hero">
        <div class="sasco-hero-top">
          <div class="hero-brand">⚡ ChargeSpot</div>
          <span class="hero-badge">الرياض • متاح الآن ${totalAvail} شاحن</span>
        </div>
        <p class="hero-greeting">مرحباً،</p>
        <div class="hero-title">${escapeHtml(state.driver.name)}</div>
      </div>

      <div class="page-pad">
        <!-- SASCO-Style 2 Top Gradient Cards -->
        <div class="top-cards-grid">
          <div class="grad-mini-card blue" id="home-vehicle-card">
            <div class="grad-mini-label">سيارتي النشطة</div>
            <div>
              <div class="grad-mini-val">${veh ? escapeHtml(`${veh.make} ${veh.model}`.trim() || veh.plateNumber) : 'أضف مركبة'}</div>
              <div class="grad-mini-sub">${veh ? `${veh.connectorType} • بطارية ${veh.currentSocPercent}%` : 'مطلوبة للحجز المتوافق'}</div>
            </div>
            <span class="grad-plus">${veh ? '⇄' : '+'}</span>
          </div>

          <div class="grad-mini-card teal" id="home-location-card">
            <div class="grad-mini-label">أقرب محطة إليك</div>
            <div>
              <div class="grad-mini-val">${stationsData.stations[0] ? escapeHtml(stationsData.stations[0].name.replace('محطة ', '')) : 'الرياض'}</div>
              <div class="grad-mini-sub">${stationsData.stations[0] ? `${stationsData.stations[0].distanceKm} كم • ${stationsData.stations[0].availableChargers} متاح` : 'تصفح المحطات'}</div>
            </div>
            <span class="grad-plus">📍</span>
          </div>
        </div>

        <!-- Live Active Session / Confirmed Booking / Unpaid Invoice Banner -->
        ${
          state.activeSession
            ? `
          <div class="active-grad-card" id="home-live-banner" style="cursor:pointer">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong>⚡ جلسة شحن جارية الآن</strong>
              <span class="badge" style="background:rgba(255,255,255,0.2);color:#fff">${state.activeSession.currentSocPercent}%</span>
            </div>
            <div style="font-size:13px;margin-top:6px;opacity:0.95">${escapeHtml(state.activeSession.stationName)} (${state.activeSession.portCode})</div>
            <div style="display:flex;justify-content:space-between;margin-top:10px;font-size:13px">
              <span class="ltr-num">${state.activeSession.energyKWh} kWh</span>
              <strong class="ltr-num">${formatSAR(state.activeSession.totalCost)}</strong>
            </div>
          </div>
        `
            : unpaidSession
            ? `
          <div class="status-banner-card" style="border-color:#F59E0B;background:#FFFBEB">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px">
              <div>
                <strong style="color:#92400E">💳 فاتورة شحن بانتظار الدفع</strong>
                <div style="font-size:12.5px;color:#78350F">${escapeHtml(unpaidSession.stationName)} • ${unpaidSession.energyKWh} kWh • <strong>${formatSAR(unpaidSession.totalCost)}</strong></div>
              </div>
              <button class="btn btn-primary btn-sm" id="home-pay-now-btn">ادفع الآن</button>
            </div>
          </div>
        `
            : confirmedBooking
            ? `
          <div class="status-banner-card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
              <div>
                <div style="font-size:12px;color:var(--teal-700);font-weight:700">حجزك القادم المؤكد (${confirmedBooking.bookingCode})</div>
                <div style="font-weight:700;font-size:14px">${escapeHtml(confirmedBooking.stationName)}</div>
                <div style="font-size:12px;color:var(--text-secondary)">${confirmedBooking.portCode} • ${formatTimeOnly(confirmedBooking.startTime)} ← ${formatTimeOnly(confirmedBooking.endTime)}</div>
              </div>
              <button class="btn btn-primary btn-sm" id="home-checkin-btn">⚡ Check-in</button>
            </div>
          </div>
        `
            : `
          <div class="status-banner-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
              <strong style="font-size:13.5px">ملخص نشاط الشحن</strong>
              <span class="ltr-num" style="font-size:12.5px;color:var(--teal-700);font-weight:700">${sum.totalEnergyKWh} kWh</span>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:12px;color:var(--text-secondary)">
              <span>الجلسات المكتملة: <strong>${sum.totalSessions}</strong></span>
              <span>إجمالي المدفوعات: <strong class="ltr-num">${formatSAR(sum.totalPaid)}</strong></span>
            </div>
          </div>
        `
        }

        <!-- SASCO-Style Services 2-Column Grid (100% ChargeSpot User Stories) -->
        <div>
          <div class="section-head">
            <h3>خدمات الشحن</h3>
            <button class="section-link" id="home-see-all-stations">عرض المحطات ←</button>
          </div>
          <div class="services-grid">
            <div class="service-tile" id="srv-compatible">
              <div class="service-icon-box">🔌</div>
              <div class="service-title">شاحن متوافق</div>
              <div class="service-sub">${veh ? `مقبض ${veh.connectorType}` : 'ابحث حسب سيارتك'}</div>
            </div>
            <div class="service-tile" id="srv-stations">
              <div class="service-icon-box">🗺️</div>
              <div class="service-title">خريطة المحطات</div>
              <div class="service-sub">${stationsData.total} محطات بالرياض</div>
            </div>
            <div class="service-tile" id="srv-checkin">
              <div class="service-icon-box">⚡</div>
              <div class="service-title">بدء الشحن QR</div>
              <div class="service-sub">Check-in ومتابعة لحظية</div>
            </div>
            <div class="service-tile" id="srv-bookings">
              <div class="service-icon-box">🧾</div>
              <div class="service-title">حجوزاتي والإيصالات</div>
              <div class="service-sub">تعديل، إلغاء، وفواتير</div>
            </div>
            <div class="service-tile" id="srv-vehicles">
              <div class="service-icon-box">🚗</div>
              <div class="service-title">إدارة سياراتي</div>
              <div class="service-sub">${state.driver.vehicles.length} مركبة مسجلة</div>
            </div>
            <div class="service-tile" id="srv-payment">
              <div class="service-icon-box">💳</div>
              <div class="service-title">وسيلة الدفع</div>
              <div class="service-sub">${state.driver.savedPaymentMethod ? `${state.driver.savedPaymentMethod.brand} ••${state.driver.savedPaymentMethod.last4}` : 'أضف بطاقة دفع'}</div>
            </div>
          </div>
        </div>
      </div>
    `;

    document.getElementById('home-vehicle-card').onclick = () => openVehiclesManagerSheet();
    document.getElementById('home-location-card').onclick = () => navigateTo('stations');
    document.getElementById('home-see-all-stations').onclick = () => navigateTo('stations');
    if (document.getElementById('home-live-banner')) {
      document.getElementById('home-live-banner').onclick = () => navigateTo('checkin');
    }
    if (document.getElementById('home-checkin-btn')) {
      document.getElementById('home-checkin-btn').onclick = () => navigateTo('checkin');
    }
    if (document.getElementById('home-pay-now-btn')) {
      document.getElementById('home-pay-now-btn').onclick = () => openPaymentSheet(unpaidSession);
    }
    document.getElementById('srv-compatible').onclick = () => {
      state.stationsFilter.compatibleOnly = true;
      state.stationsFilter.availableOnly = true;
      navigateTo('stations');
    };
    document.getElementById('srv-stations').onclick = () => {
      state.stationsFilter.compatibleOnly = false;
      state.stationsFilter.availableOnly = false;
      navigateTo('stations');
    };
    document.getElementById('srv-checkin').onclick = () => navigateTo('checkin');
    document.getElementById('srv-bookings').onclick = () => navigateTo('bookings');
    document.getElementById('srv-vehicles').onclick = () => openVehiclesManagerSheet();
    document.getElementById('srv-payment').onclick = () => openPaymentMethodSheet();
  }

  // ==================== 2. STATIONS SEARCH, MAP & FILTER (US-12..17) ====================
  async function renderStations(el) {
    const veh = getActiveVehicle();
    const f = state.stationsFilter;
    const params = new URLSearchParams({ lat: '24.8129', lng: '46.7014' });
    if (f.q) params.set('q', f.q);
    const activeConnector = f.compatibleOnly && veh ? veh.connectorType : f.connectorType;
    if (activeConnector) params.set('connectorType', activeConnector);
    if (f.chargingType) params.set('chargingType', f.chargingType);
    if (f.maxPrice) params.set('maxPrice', f.maxPrice);
    if (f.maxDistanceKm) params.set('maxDistanceKm', f.maxDistanceKm);
    if (f.availableOnly) params.set('availableOnly', 'true');

    const data = await api.request(`/api/stations/search?${params.toString()}`);

    // Build interactive SVG map plotting stations relative to bounds
    const b = data.bounds;
    const latSpan = Math.max(0.02, b.maxLat - b.minLat);
    const lngSpan = Math.max(0.02, b.maxLng - b.minLng);
    const project = (lat, lng) => {
      const x = 30 + ((lng - b.minLng) / lngSpan) * 320;
      const y = 148 - ((lat - b.minLat) / latSpan) * 120;
      return { x: Math.round(x), y: Math.round(y) };
    };
    const uPt = project(data.userLocation.latitude, data.userLocation.longitude);
    const pinsSvg = data.stations
      .map((s) => {
        const pt = project(s.latitude, s.longitude);
        const color = s.availableChargers > 0 ? '#059669' : '#D97706';
        return `
          <g class="map-pin" data-map-station="${s.stationId}" style="cursor:pointer">
            <circle cx="${pt.x}" cy="${pt.y}" r="13" fill="${color}" fill-opacity="0.22"></circle>
            <circle cx="${pt.x}" cy="${pt.y}" r="8" fill="${color}" stroke="#fff" stroke-width="2"></circle>
            <text x="${pt.x}" y="${pt.y + 3}" text-anchor="middle" fill="#fff" font-size="9" font-weight="700">${s.availableChargers}</text>
          </g>
        `;
      })
      .join('');

    el.innerHTML = `
      <div class="sub-header">
        <h2>محطات الشحن القريبة</h2>
        <span style="font-size:12px;color:var(--teal-700);font-weight:700">${data.total} محطة</span>
      </div>

      <div class="page-pad">
        <div style="display:flex;gap:8px">
          <input id="st-search-q" class="form-control" placeholder="ابحث باسم المحطة أو الحي..." value="${escapeHtml(f.q)}" />
          <button id="st-filter-more-btn" class="btn btn-soft btn-sm">🎛️ فلترة</button>
        </div>

        <div class="chip-row">
          <button class="chip ${f.compatibleOnly ? 'active' : ''}" id="chip-compat">🚗 متوافق ${veh ? `(${veh.connectorType})` : ''}</button>
          <button class="chip ${f.availableOnly ? 'active' : ''}" id="chip-avail">🟢 متاح الآن</button>
          <button class="chip ${f.chargingType === 'DC' ? 'active' : ''}" id="chip-dc">⚡ سريع DC</button>
          <button class="chip ${f.chargingType === 'AC' ? 'active' : ''}" id="chip-ac">🔌 عادي AC</button>
          <button class="chip ${f.maxPrice === '1.5' ? 'active' : ''}" id="chip-price">💰 ≤ 1.5 ر.س</button>
        </div>

        <!-- Interactive Riyadh Stations Map -->
        <div class="map-box">
          <svg viewBox="0 0 380 175" width="100%" height="100%">
            <defs>
              <pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse">
                <path d="M 28 0 L 0 0 0 28" fill="none" stroke="#CBE5EA" stroke-width="0.8"/>
              </pattern>
            </defs>
            <rect width="380" height="175" fill="url(#grid)" />
            <path d="M 10 140 Q 140 90 365 55" stroke="#B6DCE4" stroke-width="5" fill="none" />
            <path d="M 180 10 L 210 170" stroke="#B6DCE4" stroke-width="4" fill="none" />
            <circle cx="${uPt.x}" cy="${uPt.y}" r="7" fill="#1D4ED8" stroke="#fff" stroke-width="2.5"></circle>
            ${pinsSvg}
          </svg>
          <div class="map-legend">🔵 موقعك • 🟢 متاح • اضغط على المحطة للحجز</div>
        </div>

        ${
          data.stations.length === 0
            ? '<div class="m-card" style="text-align:center;color:var(--text-muted)">لا توجد محطات تطابق الفلاتر المختارة — جرّب تخفيف الفلترة</div>'
            : data.stations
                .map(
                  (s) => `
          <div class="m-card" data-open-station="${s.stationId}" style="cursor:pointer">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
              <div>
                <strong style="font-size:15px">${escapeHtml(s.name)}</strong>
                <div style="font-size:12px;color:var(--text-secondary);margin-top:2px">📍 ${escapeHtml(s.address)}</div>
              </div>
              <span class="badge ${s.availableChargers > 0 ? 'badge-available' : 'badge-reserved'}">
                ${s.availableChargers}/${s.totalChargers} متاح
              </span>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:10px;padding-top:10px;border-top:1px solid var(--border-color);font-size:12.5px">
              <span>🚗 ${s.distanceKm} كم (${s.estimatedDriveMinutes} د)</span>
              <span>المقابس: <strong>${s.supportedConnectors.join('، ')}</strong></span>
              <strong style="color:var(--teal-800)" class="ltr-num">${s.minPricePerKWh} ر.س/kWh</strong>
            </div>
          </div>
        `
                )
                .join('')
        }
      </div>
    `;

    document.getElementById('st-search-q').onchange = (e) => {
      state.stationsFilter.q = e.target.value.trim();
      renderScreen();
    };
    document.getElementById('chip-compat').onclick = () => {
      if (!veh) {
        showToast('أضف سيارتك أولاً لتفعيل الفلترة التلقائية بالمقبض', 'warning');
        return;
      }
      state.stationsFilter.compatibleOnly = !state.stationsFilter.compatibleOnly;
      if (state.stationsFilter.compatibleOnly) state.stationsFilter.connectorType = '';
      renderScreen();
    };
    document.getElementById('chip-avail').onclick = () => {
      state.stationsFilter.availableOnly = !state.stationsFilter.availableOnly;
      renderScreen();
    };
    document.getElementById('chip-dc').onclick = () => {
      state.stationsFilter.chargingType = state.stationsFilter.chargingType === 'DC' ? '' : 'DC';
      renderScreen();
    };
    document.getElementById('chip-ac').onclick = () => {
      state.stationsFilter.chargingType = state.stationsFilter.chargingType === 'AC' ? '' : 'AC';
      renderScreen();
    };
    document.getElementById('chip-price').onclick = () => {
      state.stationsFilter.maxPrice = state.stationsFilter.maxPrice === '1.5' ? '' : '1.5';
      renderScreen();
    };
    document.getElementById('st-filter-more-btn').onclick = () => openAdvancedFilterSheet();

    el.querySelectorAll('[data-open-station], [data-map-station]').forEach((node) => {
      node.onclick = () => openStationDetailSheet(node.dataset.openStation || node.dataset.mapStation);
    });
  }

  function openAdvancedFilterSheet() {
    const f = state.stationsFilter;
    openSheet(
      'فلترة المحطات المتقدمة',
      `
      <form id="adv-filter-form">
        <div class="form-group">
          <label>نوع المقبض (Connector)</label>
          <select name="connectorType" class="form-control">
            <option value="">الكل</option>
            ${['CCS2', 'Type2', 'CHAdeMO', 'Tesla-NACS']
              .map((c) => `<option value="${c}" ${f.connectorType === c ? 'selected' : ''}>${c}</option>`)
              .join('')}
          </select>
        </div>
        <div class="form-group">
          <label>أقصى مسافة (كم)</label>
          <input name="maxDistanceKm" type="number" step="1" class="form-control ltr-num" placeholder="مثال: 10" value="${escapeHtml(f.maxDistanceKm)}" />
        </div>
        <div class="form-group">
          <label>أقصى سعر (ريال / kWh)</label>
          <input name="maxPrice" type="number" step="0.1" class="form-control ltr-num" placeholder="مثال: 1.6" value="${escapeHtml(f.maxPrice)}" />
        </div>
        <div style="display:flex;gap:8px">
          <button type="submit" class="btn btn-primary" style="flex:1">تطبيق الفلتر</button>
          <button type="button" id="reset-filters-btn" class="btn btn-outline">إعادة ضبط</button>
        </div>
      </form>
      `
    );
    document.getElementById('adv-filter-form').onsubmit = (e) => {
      e.preventDefault();
      const fd = Object.fromEntries(new FormData(e.target).entries());
      state.stationsFilter.connectorType = fd.connectorType;
      if (fd.connectorType) state.stationsFilter.compatibleOnly = false;
      state.stationsFilter.maxDistanceKm = fd.maxDistanceKm;
      state.stationsFilter.maxPrice = fd.maxPrice;
      closeSheet();
      renderScreen();
    };
    document.getElementById('reset-filters-btn').onclick = () => {
      state.stationsFilter = { q: '', connectorType: '', chargingType: '', maxPrice: '', maxDistanceKm: '', availableOnly: false, compatibleOnly: false };
      closeSheet();
      renderScreen();
    };
  }

  // US-14, US-15, US-16, US-17: Station Details -> Pick Charger -> Atomic Reservation
  async function openStationDetailSheet(stationId) {
    const st = await api.request(`/api/stations/${stationId}?lat=24.8129&lng=46.7014`);
    const veh = getActiveVehicle();
    openSheet(
      st.name,
      `
      <div style="font-size:13px;color:var(--text-secondary)">
        📍 ${escapeHtml(st.address)} • 🚗 ${st.distanceKm} كم (${st.estimatedDriveMinutes} دقيقة) • 🕒 ${escapeHtml(st.operatingHours)}
      </div>
      ${
        veh
          ? `<div style="background:var(--teal-50);padding:9px 12px;border-radius:12px;font-size:12.5px">
              سيارتك المختارة: <strong>${escapeHtml(`${veh.make} ${veh.model}`.trim())}</strong> — مقبض <strong>${veh.connectorType}</strong>
            </div>`
          : `<div style="background:#FEF3C7;padding:9px 12px;border-radius:12px;font-size:12.5px;color:#92400E">
              ⚠️ يرجى إضافة مركبة كهربائية أولاً قبل الحجز
            </div>`
      }
      <div style="font-weight:700;font-size:14px;margin-top:4px">منافذ الشحن المتاحة بالمحطة (التوفر المباشر):</div>
      ${st.chargers
        .map((c) => {
          const isCompat = !veh || veh.connectorType === c.connectorType;
          const canBook = c.status !== 'OutOfService' && !c.isFlagged;
          return `
          <div class="m-card" style="padding:12px;border-color:${isCompat ? 'var(--border-color)' : '#FECACA'}">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong class="ltr-num">${escapeHtml(c.portCode)}</strong>
              ${statusBadge(c.status, c.isFlagged)}
            </div>
            <div style="font-size:12.5px;color:var(--text-secondary);margin:6px 0">
              المقبض: <strong>${c.connectorType}</strong> • ${c.chargingType} (${c.powerKw} kW) •
              <strong style="color:var(--teal-800)" class="ltr-num">${c.pricePerKWh} ر.س/kWh</strong>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px">
              <span style="font-size:12px;font-weight:600;color:${isCompat ? '#047857' : '#B91C1C'}">
                ${isCompat ? '✓ متوافق مع سيارتك' : '✕ غير متوافق مع مقبض سيارتك'}
              </span>
              <button class="btn btn-primary btn-sm" data-book-charger="${c.chargerId}" ${!canBook ? 'disabled' : ''}>
                حجز موعد
              </button>
            </div>
          </div>
        `;
        })
        .join('')}
      `
    );

    sheetBody.querySelectorAll('[data-book-charger]').forEach((btn) => {
      btn.onclick = () => openSlotBookingSheet(btn.dataset.bookCharger);
    });
  }

  async function openSlotBookingSheet(chargerId) {
    const vehicles = state.driver.vehicles || [];
    if (!vehicles.length) {
      showToast('يجب إضافة سيارة كهربائية أولاً قبل الحجز', 'warning');
      openVehicleModal();
      return;
    }
    const veh = getActiveVehicle();
    const slotData = await api.request(`/api/chargers/${chargerId}/slots?vehicleId=${veh.vehicleId}`);
    let selectedSlotIndex = slotData.slots.findIndex((s) => s.available);

    function renderSlotButton(sl, idx) {
      return `
        <button type="button" class="slot-btn ${selectedSlotIndex === idx ? 'selected' : ''}" data-slot-idx="${idx}" ${!sl.available ? 'disabled' : ''}>
          <div class="ltr-num">${formatTimeOnly(sl.startTime)} ← ${formatTimeOnly(sl.endTime)}</div>
          <div style="font-size:11px;color:var(--text-muted)">${sl.available ? 'متاح' : 'محجوز'}</div>
        </button>
      `;
    }

    function renderSlotSheet() {
      const morningSlots = slotData.slots
        .map((sl, idx) => ({ sl, idx }))
        .filter(({ sl }) => getTimePeriod(sl.startTime) === 'am');
      const eveningSlots = slotData.slots
        .map((sl, idx) => ({ sl, idx }))
        .filter(({ sl }) => getTimePeriod(sl.startTime) === 'pm');

      const groupedSlotsHtml = `
        ${
          morningSlots.length
            ? `<div style="font-size:12.5px;font-weight:700;color:var(--teal-800);margin-top:4px">☀️ الفترة الصباحية (ص)</div>
               <div class="slots-grid">${morningSlots.map(({ sl, idx }) => renderSlotButton(sl, idx)).join('')}</div>`
            : ''
        }
        ${
          eveningSlots.length
            ? `<div style="font-size:12.5px;font-weight:700;color:var(--teal-800);margin-top:8px">🌙 الفترة المسائية (م)</div>
               <div class="slots-grid">${eveningSlots.map(({ sl, idx }) => renderSlotButton(sl, idx)).join('')}</div>`
            : ''
        }
      `;

      openSheet(
        `حجز الشاحن ${slotData.charger.portCode}`,
        `
        <div style="font-size:13px;color:var(--text-secondary)">
          ${escapeHtml(slotData.charger.stationName)} • ${slotData.charger.connectorType} (${slotData.charger.chargingType}) • <strong class="ltr-num">${slotData.charger.pricePerKWh} ر.س/kWh</strong>
        </div>
        <div class="form-group" style="margin:4px 0">
          <label>اختر السيارة</label>
          <select id="booking-vehicle-sel" class="form-control">
            ${vehicles
              .map(
                (v) => `<option value="${v.vehicleId}" ${v.vehicleId === veh.vehicleId ? 'selected' : ''}>${escapeHtml(`${v.make} ${v.model}`.trim())} (${v.plateNumber}) — ${v.connectorType}</option>`
              )
              .join('')}
          </select>
        </div>
        ${
          !slotData.compatible
            ? `<div style="background:#FEE2E2;color:#B91C1C;padding:10px;border-radius:12px;font-size:12.5px">⚠️ ${escapeHtml(slotData.incompatibilityReason)}</div>`
            : ''
        }
        <div style="font-size:13px;font-weight:700">اختر الفترة الزمنية المتاحة (مدة الساعة الواحدة):</div>
        ${groupedSlotsHtml}
        <div style="font-size:12px;color:var(--text-secondary);background:var(--bg-subtle);padding:9px 12px;border-radius:10px">
          ⏱️ مهلة الحضور (Check-in): <strong>${slotData.gracePeriodMinutes} دقيقة</strong> من وقت البداية، بعدها يتحرر الشاحن تلقائياً.
        </div>
        <button id="confirm-booking-btn" class="btn btn-primary btn-block" ${selectedSlotIndex < 0 ? 'disabled' : ''}>
          تأكيد الحجز الآن
        </button>
        `
      );

      document.getElementById('booking-vehicle-sel').onchange = (e) => {
        state.selectedVehicleId = e.target.value;
        openSlotBookingSheet(chargerId);
      };
      sheetBody.querySelectorAll('[data-slot-idx]').forEach((b) => {
        b.onclick = () => {
          selectedSlotIndex = Number(b.dataset.slotIdx);
          renderSlotSheet();
        };
      });
      document.getElementById('confirm-booking-btn').onclick = async () => {
        const chosen = slotData.slots[selectedSlotIndex];
        try {
          const res = await api.request('/api/reservations', {
            method: 'POST',
            body: {
              vehicleId: document.getElementById('booking-vehicle-sel').value,
              chargerId,
              startTime: chosen.startTime,
              endTime: chosen.endTime,
            },
          });
          showToast('تم تأكيد حجز الشاحن بنجاح!', 'success');
          showBookingConfirmationSheet(res.digitalBookingConfirmation);
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    }

    renderSlotSheet();
  }

  function showBookingConfirmationSheet(conf) {
    openSheet(
      '✅ تأكيد الحجز الرقمي',
      `
      <div class="receipt-box">
        <div style="text-align:center;margin-bottom:10px">
          <div style="font-size:12px;color:var(--text-secondary)">رمز الحجز الرقمي</div>
          <div class="ltr-num" style="font-size:22px;font-weight:700;color:var(--teal-800)">${escapeHtml(conf.bookingCode)}</div>
        </div>
        <div class="receipt-row"><span>المحطة</span><strong>${escapeHtml(conf.stationName)}</strong></div>
        <div class="receipt-row"><span>منفذ الشحن</span><strong class="ltr-num">${escapeHtml(conf.portCode)} (${conf.connectorType})</strong></div>
        <div class="receipt-row"><span>وقت البداية</span><strong>${formatDateTime(conf.startTime)}</strong></div>
        <div class="receipt-row"><span>وقت النهاية</span><strong>${formatDateTime(conf.endTime)}</strong></div>
        <div class="receipt-row"><span>آخر موعد للـ Check-in</span><strong style="color:#B45309">${formatDateTime(conf.checkinDeadline)}</strong></div>
      </div>
      <button id="go-checkin-after-book" class="btn btn-primary btn-block">⚡ الانتقال لبدء الشحن (Check-in)</button>
      <button id="close-conf-btn" class="btn btn-outline btn-block">عرض في حجوزاتي</button>
      `
    );
    document.getElementById('go-checkin-after-book').onclick = () => {
      closeSheet();
      navigateTo('checkin');
    };
    document.getElementById('close-conf-btn').onclick = () => {
      closeSheet();
      navigateTo('bookings');
    };
  }

  // ==================== 3. CHECK-IN QR & LIVE CHARGING MONITOR (US-21..24) ====================
  async function renderCheckin(el) {
    // Case A: Active Charging Session Live Monitor
    if (state.activeSession) {
      const s = state.activeSession;
      const pct = Math.min(100, Math.round(s.currentSocPercent));
      el.innerHTML = `
        <div class="qr-screen">
          <div class="qr-top">
            <div style="font-size:13px;opacity:0.9">جلسة شحن نشطة عبر حساس IoT</div>
            <h2 style="margin:4px 0 0;font-size:19px">${escapeHtml(s.stationName)}</h2>
            <div class="ltr-num" style="font-size:13px;opacity:0.9">${escapeHtml(s.portCode)} • ${s.chargingType} (${s.powerKw} kW)</div>

            <div class="charge-ring" style="--pct:${pct}">
              <div class="charge-ring-inner">
                <div class="ltr-num" style="font-size:32px;font-weight:700">${pct}%</div>
                <div style="font-size:12px;opacity:0.9">نسبة البطارية</div>
              </div>
            </div>

            <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-top:10px">
              <div style="background:rgba(255,255,255,0.16);border-radius:14px;padding:10px 6px">
                <div style="font-size:11px;opacity:0.9">الطاقة</div>
                <div class="ltr-num" style="font-weight:700;font-size:15px">${s.energyKWh} kWh</div>
              </div>
              <div style="background:rgba(255,255,255,0.16);border-radius:14px;padding:10px 6px">
                <div style="font-size:11px;opacity:0.9">السعر المثبت</div>
                <div class="ltr-num" style="font-weight:700;font-size:15px">${s.appliedRatePerKWh} ر.س</div>
              </div>
              <div style="background:rgba(255,255,255,0.16);border-radius:14px;padding:10px 6px">
                <div style="font-size:11px;opacity:0.9">التكلفة الآن</div>
                <div class="ltr-num" style="font-weight:700;font-size:15px">${formatSAR(s.totalCost)}</div>
              </div>
            </div>
          </div>

          <div class="qr-drawer">
            <div style="background:var(--teal-50);padding:12px;border-radius:14px;font-size:12.5px;color:var(--teal-900);margin-bottom:14px">
              🔋 <strong>التوقف التلقائي:</strong> تنتهي الجلسة تلقائياً عند وصول البطارية <strong>100%</strong> (${s.targetEnergyKWh} kWh) أو عند انتهاء وقت الحجز (${formatTimeOnly(s.reservationEnd)}).
            </div>
            <button id="sim-auto-complete-btn" class="btn btn-primary btn-block" style="margin-bottom:10px">
              ⚡ محاكاة اكتمال البطارية 100% (توقف تلقائي IoT)
            </button>
            <button id="stop-session-now-btn" class="btn btn-outline btn-block">
              ⏹️ إنهاء الشحن الآن والانتقال للدفع
            </button>
          </div>
        </div>
      `;

      document.getElementById('sim-auto-complete-btn').onclick = async () => {
        try {
          const completed = await api.request(`/api/sessions/${s.sessionId}/simulate-complete`, { method: 'POST', body: {} });
          showToast('🔋 اكتملت البطارية 100% وتوقفت الجلسة تلقائياً!', 'success');
          await renderScreen();
          openPaymentSheet(completed);
        } catch (err) {
          showToast(err.message, 'error');
        }
      };

      document.getElementById('stop-session-now-btn').onclick = async () => {
        try {
          const completed = await api.request(`/api/sessions/${s.sessionId}/stop`, { method: 'POST', body: {} });
          showToast('تم إنهاء جلسة الشحن وحساب التكلفة', 'success');
          await renderScreen();
          openPaymentSheet(completed);
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
      return;
    }

    // Case B: SASCO-Style Scan QR / Check-in Screen
    const confirmedBookings = state.history.reservations.filter((r) => r.status === 'Confirmed' && !r.sessionId);
    const firstB = confirmedBookings[0];

    el.innerHTML = `
      <div class="qr-screen">
        <div class="qr-top">
          <h2 style="margin:0;font-size:20px">بدء الشحن (Check-in / QR)</h2>
          <p style="margin:4px 0 0;font-size:12.5px;opacity:0.92">
            ${firstB ? `${escapeHtml(firstB.stationName)} • ${firstB.portCode}` : 'امسح رمز الشاحن أو أدخل رمز المنفذ/الحجز'}
          </p>

          <!-- Clean Stylized QR Visual -->
          <div class="qr-card-frame">
            <svg viewBox="0 0 120 120" width="164" height="164">
              <rect x="4" y="4" width="32" height="32" rx="4" fill="none" stroke="#0F2530" stroke-width="6"/>
              <rect x="13" y="13" width="14" height="14" rx="2" fill="#007C91"/>
              <rect x="84" y="4" width="32" height="32" rx="4" fill="none" stroke="#0F2530" stroke-width="6"/>
              <rect x="93" y="13" width="14" height="14" rx="2" fill="#007C91"/>
              <rect x="4" y="84" width="32" height="32" rx="4" fill="none" stroke="#0F2530" stroke-width="6"/>
              <rect x="13" y="93" width="14" height="14" rx="2" fill="#007C91"/>
              <rect x="46" y="10" width="10" height="10" fill="#0F2530"/><rect x="64" y="10" width="10" height="22" fill="#0F2530"/>
              <rect x="46" y="46" width="28" height="28" rx="6" fill="#0095A8"/>
              <text x="60" y="66" text-anchor="middle" fill="#fff" font-size="18">⚡</text>
              <rect x="10" y="48" width="12" height="24" fill="#0F2530"/><rect x="28" y="54" width="10" height="12" fill="#0F2530"/>
              <rect x="84" y="48" width="12" height="14" fill="#0F2530"/><rect x="102" y="54" width="12" height="20" fill="#0F2530"/>
              <rect x="48" y="86" width="16" height="10" fill="#0F2530"/><rect x="74" y="84" width="12" height="28" fill="#0F2530"/>
              <rect x="94" y="96" width="20" height="16" fill="#0F2530"/><rect x="48" y="104" width="18" height="10" fill="#0F2530"/>
            </svg>
          </div>

          <div style="font-size:12px;opacity:0.9">
            ${firstB ? `رمز الحجز الجاهز: <strong class="ltr-num">${firstB.bookingCode}</strong>` : 'احجز شاحناً من تبويب المحطات ثم اعمل Check-in هنا'}
          </div>
        </div>

        <div class="qr-drawer">
          <h3 style="margin:0 0 12px;font-size:16px">الحجوزات الجاهزة للـ Check-in</h3>
          ${
            confirmedBookings.length === 0
              ? `<div class="m-card" style="text-align:center">
                  <p style="margin:0 0 10px;color:var(--text-secondary);font-size:13.5px">لا يوجد لديك حجز مؤكد حالياً</p>
                  <button id="qr-go-book-btn" class="btn btn-primary btn-sm">احجز شاحناً الآن</button>
                </div>`
              : confirmedBookings
                  .map(
                    (b) => `
              <div class="m-card" style="margin-bottom:10px;border-color:var(--teal-500)">
                <div style="display:flex;justify-content:space-between;align-items:center">
                  <strong class="ltr-num">${escapeHtml(b.portCode)}</strong>
                  <span class="badge badge-confirmed">${b.bookingCode}</span>
                </div>
                <div style="font-size:13px;font-weight:600;margin-top:4px">${escapeHtml(b.stationName)}</div>
                <div style="font-size:12px;color:var(--text-secondary);margin-bottom:10px">
                  🚗 ${escapeHtml(b.vehicleLabel)} (${escapeHtml(b.plateNumber)}) • ${formatTimeOnly(b.startTime)} ← ${formatTimeOnly(b.endTime)}
                </div>
                <button class="btn btn-primary btn-block btn-sm" data-start-res="${b.reservationId}">
                  ⚡ تأكيد الوصول وبدء الشحن الآن
                </button>
              </div>
            `
                  )
                  .join('')
          }

          <form id="manual-qr-form" style="margin-top:16px;padding-top:14px;border-top:1px solid var(--border-color)">
            <div class="form-group" style="margin-bottom:10px">
              <label>أو أدخل رمز المنفذ (QR Code) يدوياً</label>
              <input id="manual-port-code" class="form-control ltr-num" placeholder="مثال: IMAM-DC-01" />
            </div>
            <button type="submit" class="btn btn-outline btn-block btn-sm">بدء الشحن برمز المنفذ</button>
          </form>
        </div>
      </div>
    `;

    if (document.getElementById('qr-go-book-btn')) {
      document.getElementById('qr-go-book-btn').onclick = () => navigateTo('stations');
    }
    el.querySelectorAll('[data-start-res]').forEach((b) => {
      b.onclick = async () => {
        try {
          await api.request('/api/sessions/checkin', { method: 'POST', body: { reservationId: b.dataset.startRes } });
          showToast('⚡ تم الـ Check-in وبدأت جلسة الشحن!', 'success');
          renderScreen();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
    document.getElementById('manual-qr-form').onsubmit = async (e) => {
      e.preventDefault();
      const code = document.getElementById('manual-port-code').value.trim();
      if (!code) return;
      try {
        await api.request('/api/sessions/checkin', { method: 'POST', body: { portCode: code } });
        showToast('⚡ تم التحقق من رمز الشاحن وبدأت الجلسة!', 'success');
        renderScreen();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  // ==================== 4. BOOKINGS, HISTORY & DIGITAL RECEIPTS (US-19, 20, 24, 25) ====================
  async function renderBookings(el) {
    const { reservations, sessions, summary } = state.history;
    const activeReservations = reservations.filter((r) => r.status === 'Confirmed');

    el.innerHTML = `
      <div class="sub-header">
        <h2>حجوزاتي وسجل الشحن</h2>
        <span class="ltr-num" style="font-size:12.5px;color:var(--teal-700);font-weight:700">${summary.totalEnergyKWh} kWh</span>
      </div>

      <!-- SASCO Balance-Style Two Segmented Tabs -->
      <div class="sasco-tabs">
        <button class="${state.bookingsSubTab === 'active' ? 'active' : ''}" id="btab-active">الحجوزات الحالية (${activeReservations.length})</button>
        <button class="${state.bookingsSubTab === 'history' ? 'active' : ''}" id="btab-history">السجل والإيصالات (${sessions.length})</button>
      </div>

      <div class="page-pad" id="bookings-body"></div>
    `;

    document.getElementById('btab-active').onclick = () => {
      state.bookingsSubTab = 'active';
      renderScreen();
    };
    document.getElementById('btab-history').onclick = () => {
      state.bookingsSubTab = 'history';
      renderScreen();
    };

    const body = document.getElementById('bookings-body');
    if (state.bookingsSubTab === 'active') {
      if (activeReservations.length === 0) {
        body.innerHTML = `
          <div class="m-card" style="text-align:center">
            <p style="color:var(--text-secondary);margin:0 0 12px">لا توجد حجوزات نشطة حالياً</p>
            <button id="empty-book-btn" class="btn btn-primary btn-sm">ابحث عن محطة واحجز الآن</button>
          </div>
        `;
        document.getElementById('empty-book-btn').onclick = () => navigateTo('stations');
      } else {
        body.innerHTML = activeReservations
          .map(
            (r) => `
          <div class="m-card">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong class="ltr-num">${escapeHtml(r.bookingCode)}</strong>
              ${statusBadge(r.status)}
            </div>
            <div style="font-weight:700;margin-top:6px">${escapeHtml(r.stationName)}</div>
            <div style="font-size:12.5px;color:var(--text-secondary);margin-top:2px">
              منفذ <span class="ltr-num">${r.portCode}</span> (${r.connectorType}) • 🚗 ${escapeHtml(r.vehicleLabel)}
            </div>
            <div style="font-size:12.5px;margin-top:6px">
              🕒 ${formatDateTime(r.startTime)} ← ${formatTimeOnly(r.endTime)}
            </div>
            <div style="font-size:11.5px;color:#B45309;margin-top:3px">
              ⏱️ مهلة الحضور حتى: ${formatDateTime(r.checkinDeadline)}
            </div>
            <div style="display:flex;gap:8px;margin-top:12px">
              ${
                !r.sessionId
                  ? `<button class="btn btn-primary btn-sm" style="flex:1" data-go-checkin="${r.reservationId}">⚡ بدء الشحن</button>
                     <button class="btn btn-soft btn-sm" data-mod-res="${r.reservationId}">تعديل</button>
                     <button class="btn btn-danger btn-sm" data-cancel-res="${r.reservationId}">إلغاء</button>`
                  : `<button class="btn btn-primary btn-sm btn-block" data-open-live>⚡ متابعة الجلسة الجارية</button>`
              }
            </div>
          </div>
        `
          )
          .join('');

        const resMap = new Map(activeReservations.map((r) => [r.reservationId, r]));
        body.querySelectorAll('[data-go-checkin]').forEach((b) => {
          b.onclick = () => navigateTo('checkin');
        });
        body.querySelectorAll('[data-open-live]').forEach((b) => {
          b.onclick = () => navigateTo('checkin');
        });
        body.querySelectorAll('[data-cancel-res]').forEach((b) => {
          b.onclick = async () => {
            if (!confirm('هل تريد إلغاء الحجز وتحرير الشاحن؟')) return;
            try {
              await api.request(`/api/reservations/${b.dataset.cancelRes}/cancel`, { method: 'POST', body: {} });
              showToast('تم إلغاء الحجز وتحرير الشاحن بنجاح', 'success');
              renderScreen();
            } catch (err) {
              showToast(err.message, 'error');
            }
          };
        });
        body.querySelectorAll('[data-mod-res]').forEach((b) => {
          b.onclick = () => openModifyReservationSheet(resMap.get(b.dataset.modRes));
        });
      }
    } else {
      // Sessions & Receipts + Past Reservations
      const sessMap = new Map(sessions.map((s) => [s.sessionId, s]));
      body.innerHTML = `
        ${
          sessions.length === 0
            ? '<div class="m-card" style="text-align:center;color:var(--text-muted)">لا توجد جلسات شحن سابقة بعد</div>'
            : sessions
                .map(
                  (s) => `
          <div class="m-card">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong style="font-size:14px">${escapeHtml(s.stationName)}</strong>
              ${s.isPaid ? '<span class="badge badge-succeeded">مدفوع ✓</span>' : s.status === 'Active' ? '<span class="badge badge-occupied">جاري الشحن</span>' : '<span class="badge badge-reserved">بانتظار الدفع</span>'}
            </div>
            <div style="font-size:12px;color:var(--text-secondary);margin-top:3px">
              ${s.portCode} • ${escapeHtml(s.vehicleLabel)} • ${formatDateTime(s.startedAt)}
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:10px;padding-top:8px;border-top:1px solid var(--border-color)">
              <span class="ltr-num" style="font-size:13px">⚡ ${s.energyKWh} kWh × ${s.appliedRatePerKWh}</span>
              <strong class="ltr-num" style="color:var(--teal-800);font-size:15px">${formatSAR(s.totalCost)}</strong>
            </div>
            <div style="margin-top:10px">
              ${
                s.isPaid
                  ? `<button class="btn btn-soft btn-sm btn-block" data-view-receipt="${s.sessionId}">🧾 عرض الإيصال الرقمي</button>`
                  : s.status === 'Completed'
                  ? `<button class="btn btn-primary btn-sm btn-block" data-pay-session="${s.sessionId}">💳 دفع الفاتورة الآن</button>`
                  : ''
              }
            </div>
          </div>
        `
                )
                .join('')
        }
      `;

      body.querySelectorAll('[data-view-receipt]').forEach((b) => {
        b.onclick = () => openReceiptSheet(sessMap.get(b.dataset.viewReceipt));
      });
      body.querySelectorAll('[data-pay-session]').forEach((b) => {
        b.onclick = () => openPaymentSheet(sessMap.get(b.dataset.paySession));
      });
    }
  }

  function openModifyReservationSheet(res) {
    const startDate = new Date(res.startTime);
    const plus30 = new Date(startDate.getTime() + 30 * 60000);
    const plus60 = new Date(startDate.getTime() + 60 * 60000);
    openSheet(
      `تعديل موعد الحجز (${res.bookingCode})`,
      `
      <p style="font-size:13px;color:var(--text-secondary);margin:0">اختر التعديل السريع لموعد حجزك على <strong>${escapeHtml(res.portCode)}</strong>:</p>
      <button class="sheet-option" id="mod-shift-30">
        <span class="menu-icon">⏩</span>
        <div>
          <div style="font-weight:700">تأجيل البداية 30 دقيقة</div>
          <div style="font-size:12px;color:var(--text-muted)">${formatTimeOnly(plus30.toISOString())} ← ${formatTimeOnly(new Date(plus30.getTime() + 60 * 60000).toISOString())}</div>
        </div>
      </button>
      <button class="sheet-option" id="mod-shift-60">
        <span class="menu-icon">🕒</span>
        <div>
          <div style="font-weight:700">تأجيل البداية ساعة كاملة</div>
          <div style="font-size:12px;color:var(--text-muted)">${formatTimeOnly(plus60.toISOString())} ← ${formatTimeOnly(new Date(plus60.getTime() + 60 * 60000).toISOString())}</div>
        </div>
      </button>
      `
    );
    const submitShift = async (mins) => {
      const ns = new Date(startDate.getTime() + mins * 60000).toISOString();
      const ne = new Date(startDate.getTime() + (mins + 60) * 60000).toISOString();
      try {
        await api.request(`/api/reservations/${res.reservationId}`, {
          method: 'PUT',
          body: { startTime: ns, endTime: ne },
        });
        showToast('تم تعديل وقت الحجز بنجاح', 'success');
        closeSheet();
        renderScreen();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
    document.getElementById('mod-shift-30').onclick = () => submitShift(30);
    document.getElementById('mod-shift-60').onclick = () => submitShift(60);
  }

  function openPaymentSheet(session) {
    const pm = state.driver.savedPaymentMethod;
    openSheet(
      '💳 سداد فاتورة جلسة الشحن',
      `
      <div class="receipt-box">
        <div class="receipt-row"><span>المحطة والمنفذ</span><strong>${escapeHtml(session.stationName)} (${session.portCode})</strong></div>
        <div class="receipt-row"><span>سبب الانتهاء</span><span>${END_REASON_AR[session.endReason] || 'مكتمل'}</span></div>
        <div class="receipt-row"><span>الطاقة المستهلكة</span><strong class="ltr-num">${session.energyKWh} kWh</strong></div>
        <div class="receipt-row"><span>السعر المثبت وقت الشحن</span><strong class="ltr-num">${session.appliedRatePerKWh} ر.س / kWh</strong></div>
        <div class="receipt-row" style="font-size:16px"><strong>الإجمالي المطلوب</strong><strong class="ltr-num" style="color:var(--teal-800)">${formatSAR(session.totalCost)}</strong></div>
      </div>

      ${
        pm
          ? `<div style="background:var(--teal-50);padding:12px;border-radius:14px;font-size:13px">
              وسيلة الدفع المحفوظة: <strong>${escapeHtml(pm.brand)} •••• ${pm.last4}</strong> (ينتهي ${pm.expiry})
            </div>
            <button id="pay-confirm-btn" class="btn btn-primary btn-block">تأكيد الدفع (${formatSAR(session.totalCost)})</button>`
          : `<div style="background:#FEF3C7;padding:12px;border-radius:14px;font-size:13px;color:#92400E">
              لا توجد وسيلة دفع محفوظة — أضف بطاقة دفع أولاً
            </div>
            <button id="pay-add-pm-btn" class="btn btn-primary btn-block">+ إضافة وسيلة دفع</button>`
      }
      `
    );

    if (document.getElementById('pay-add-pm-btn')) {
      document.getElementById('pay-add-pm-btn').onclick = () => openPaymentMethodSheet();
    }
    if (document.getElementById('pay-confirm-btn')) {
      document.getElementById('pay-confirm-btn').onclick = async () => {
        try {
          const out = await api.request(`/api/sessions/${session.sessionId}/pay`, { method: 'POST', body: {} });
          if (out.payment.status === 'Succeeded') {
            showToast('✅ تمت عملية الدفع بنجاح وصدر الإيصال الرقمي!', 'success');
            await renderScreen();
            openReceiptSheet(out.session);
          } else {
            showToast(out.payment.failureReason || 'فشل الدفع — أعد المحاولة', 'error');
          }
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    }
  }

  function openReceiptSheet(session) {
    const p = session.paymentConfirmation;
    openSheet(
      '🧾 الإيصال الرقمي وتأكيد الدفع',
      `
      <div class="receipt-box">
        <div style="text-align:center;margin-bottom:10px">
          <div style="font-size:28px">✅</div>
          <div style="font-weight:700;color:#047857">تم السداد بنجاح</div>
          <div class="ltr-num" style="font-size:13px;color:var(--text-secondary)">${escapeHtml(p?.confirmationCode || session.bookingCode)}</div>
        </div>
        <div class="receipt-row"><span>المرجع البنكي</span><strong class="ltr-num">${escapeHtml(p?.gatewayReference || '—')}</strong></div>
        <div class="receipt-row"><span>رمز الحجز</span><strong class="ltr-num">${escapeHtml(session.bookingCode)}</strong></div>
        <div class="receipt-row"><span>المحطة</span><strong>${escapeHtml(session.stationName)}</strong></div>
        <div class="receipt-row"><span>السيارة</span><strong>${escapeHtml(session.vehicleLabel)} (${escapeHtml(session.plateNumber)})</strong></div>
        <div class="receipt-row"><span>الطاقة المستهلكة</span><strong class="ltr-num">${session.energyKWh} kWh</strong></div>
        <div class="receipt-row"><span>التسعيرة المطبقة</span><strong class="ltr-num">${session.appliedRatePerKWh} ر.س / kWh</strong></div>
        <div class="receipt-row" style="font-size:15px"><strong>المبلغ المدفوع</strong><strong class="ltr-num" style="color:var(--teal-800)">${formatSAR(session.totalCost)}</strong></div>
        <div class="receipt-row"><span>تاريخ الدفع</span><span>${formatDateTime(p?.paidAt)}</span></div>
      </div>
      <button id="close-rcpt-btn" class="btn btn-primary btn-block">إغلاق</button>
      `
    );
    document.getElementById('close-rcpt-btn').onclick = closeSheet;
  }

  // ==================== 5. MORE / ACCOUNT SCREEN (Exact SASCO More Layout) ====================
  async function renderMore(el) {
    const d = state.driver;
    const sum = state.history.summary;

    el.innerHTML = `
      <div class="sub-header">
        <h2>المزيد وحسابي</h2>
      </div>

      <div class="page-pad">
        <!-- SASCO-Style Top Gradient Profile Summary Card -->
        <div class="more-profile-card">
          <div style="display:flex;align-items:center;gap:12px">
            <div style="width:52px;height:52px;border-radius:50%;background:rgba(255,255,255,0.2);display:flex;align-items:center;justify-content:center;font-size:24px">👤</div>
            <div>
              <div style="font-size:17px;font-weight:700">${escapeHtml(d.name)}</div>
              <div class="ltr-num" style="font-size:12.5px;opacity:0.9">${escapeHtml(d.phone || d.email)}</div>
            </div>
          </div>

          <div class="more-stats-row">
            <div>
              <div class="ltr-num" style="font-size:18px;font-weight:700">${d.vehicles.length}</div>
              <div style="font-size:11.5px;opacity:0.9">المركبات</div>
            </div>
            <div>
              <div class="ltr-num" style="font-size:18px;font-weight:700">${sum.totalSessions}</div>
              <div style="font-size:11.5px;opacity:0.9">الجلسات</div>
            </div>
            <div>
              <div class="ltr-num" style="font-size:18px;font-weight:700">${sum.totalEnergyKWh}</div>
              <div style="font-size:11.5px;opacity:0.9">kWh</div>
            </div>
          </div>
        </div>

        <div style="font-weight:700;font-size:14px;color:var(--text-secondary)">حسابي</div>
        <div class="menu-group">
          <button class="menu-item" id="more-edit-profile">
            <span class="menu-item-left"><span class="menu-icon">👤</span> تعديل الملف الشخصي</span>
            <span>‹</span>
          </button>
          <button class="menu-item" id="more-vehicles">
            <span class="menu-item-left"><span class="menu-icon">🚗</span> سياراتي الكهربائية (${d.vehicles.length})</span>
            <span>‹</span>
          </button>
          <button class="menu-item" id="more-payment">
            <span class="menu-item-left"><span class="menu-icon">💳</span> وسيلة الدفع المحفوظة</span>
            <span style="font-size:12px;color:var(--teal-700)">${d.savedPaymentMethod ? `••${d.savedPaymentMethod.last4}` : 'أضف'}</span>
          </button>
          <button class="menu-item" id="more-history">
            <span class="menu-item-left"><span class="menu-icon">🧾</span> سجل الحجوزات والإيصالات</span>
            <span>‹</span>
          </button>
        </div>

        <!-- SASCO-Style Bottom App Info & Logout Group -->
        <div class="menu-group">
          <div class="menu-item" style="cursor:default">
            <span class="menu-item-left" style="color:var(--teal-700)">إصدار التطبيق</span>
            <strong class="ltr-num" style="color:var(--teal-700)">1.0.0</strong>
          </div>
          <div class="menu-item" style="cursor:default">
            <span class="menu-item-left"><span class="menu-icon">🌐</span> اللغة</span>
            <strong style="color:var(--teal-700)">العربية</strong>
          </div>
          <button class="menu-item" id="more-logout" style="color:#B91C1C">
            <span class="menu-item-left"><span class="menu-icon" style="background:#FEE2E2;color:#B91C1C">🚪</span> تسجيل الخروج</span>
            <span>‹</span>
          </button>
        </div>
      </div>
    `;

    document.getElementById('more-edit-profile').onclick = () => openProfileSheet();
    document.getElementById('more-vehicles').onclick = () => openVehiclesManagerSheet();
    document.getElementById('more-payment').onclick = () => openPaymentMethodSheet();
    document.getElementById('more-history').onclick = () => {
      state.bookingsSubTab = 'history';
      navigateTo('bookings');
    };
    document.getElementById('more-logout').onclick = () => {
      api.setToken(null);
      if (state.pollTimer) clearInterval(state.pollTimer);
      mainApp.classList.add('hidden');
      authView.classList.remove('hidden');
      showToast('تم تسجيل الخروج بأمان');
    };
  }

  // --- Account Sub-Sheets (US-04, US-05, US-06) ---
  function openProfileSheet() {
    openSheet(
      'تعديل الملف الشخصي',
      `
      <form id="profile-edit-form">
        <div class="form-group">
          <label>الاسم الكامل</label>
          <input name="name" class="form-control" value="${escapeHtml(state.driver.name)}" required />
        </div>
        <div class="form-group">
          <label>رقم الجوال</label>
          <input name="phone" class="form-control ltr-num" value="${escapeHtml(state.driver.phone || '')}" />
        </div>
        <div class="form-group">
          <label>البريد الإلكتروني (للقراءة فقط)</label>
          <input class="form-control ltr-num" value="${escapeHtml(state.driver.email)}" disabled />
        </div>
        <button type="submit" class="btn btn-primary btn-block">حفظ التعديلات</button>
      </form>
      `
    );
    document.getElementById('profile-edit-form').onsubmit = async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(e.target).entries());
      try {
        await api.request('/api/driver/profile', { method: 'PUT', body });
        showToast('تم تحديث ملفك الشخصي بنجاح', 'success');
        closeSheet();
        renderScreen();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  function openVehiclesManagerSheet() {
    const vehicles = state.driver.vehicles || [];
    const active = getActiveVehicle();
    openSheet(
      'إدارة سياراتي الكهربائية',
      `
      ${
        vehicles.length === 0
          ? '<p style="text-align:center;color:var(--text-muted)">لا توجد مركبات مسجلة بعد</p>'
          : vehicles
              .map(
                (v) => `
          <div class="m-card" style="padding:12px;border-color:${active && active.vehicleId === v.vehicleId ? 'var(--teal-600)' : 'var(--border-color)'}">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong>🚗 ${escapeHtml(`${v.make} ${v.model}`.trim() || v.plateNumber)}</strong>
              <span class="badge badge-occupied">${v.connectorType}</span>
            </div>
            <div style="font-size:12.5px;color:var(--text-secondary);margin-top:4px">
              اللوحة: <strong>${escapeHtml(v.plateNumber)}</strong> • البطارية: <span class="ltr-num">${v.batteryCapacityKWh} kWh</span> (${v.currentSocPercent}%)
            </div>
            <div style="display:flex;gap:8px;margin-top:10px">
              <button class="btn ${active && active.vehicleId === v.vehicleId ? 'btn-primary' : 'btn-soft'} btn-sm" style="flex:1" data-select-veh="${v.vehicleId}">
                ${active && active.vehicleId === v.vehicleId ? '✓ النشطة حالياً' : 'اعتماد للبحث والحجز'}
              </button>
              <button class="btn btn-danger btn-sm" data-del-veh="${v.vehicleId}">حذف</button>
            </div>
          </div>
        `
              )
              .join('')
      }
      <button id="sheet-add-veh-btn" class="btn btn-primary btn-block">+ إضافة سيارة كهربائية جديدة</button>
      `
    );

    sheetBody.querySelectorAll('[data-select-veh]').forEach((b) => {
      b.onclick = () => {
        state.selectedVehicleId = b.dataset.selectVeh;
        showToast('تم اختيار المركبة النشطة', 'success');
        closeSheet();
        renderScreen();
      };
    });
    sheetBody.querySelectorAll('[data-del-veh]').forEach((b) => {
      b.onclick = async () => {
        try {
          await api.request(`/api/driver/vehicles/${b.dataset.delVeh}`, { method: 'DELETE' });
          showToast('تم حذف المركبة', 'success');
          await refreshCoreData();
          openVehiclesManagerSheet();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
    document.getElementById('sheet-add-veh-btn').onclick = () => openVehicleModal();
  }

  function openVehicleModal() {
    openSheet(
      'إضافة سيارة كهربائية جديدة',
      `
      <form id="add-veh-form">
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
          <div class="form-group">
            <label>الشركة المصنعة</label>
            <input name="make" class="form-control" placeholder="مثال: لوسيد" required />
          </div>
          <div class="form-group">
            <label>الموديل</label>
            <input name="model" class="form-control" placeholder="مثال: Air" required />
          </div>
        </div>
        <div class="form-group">
          <label>رقم اللوحة</label>
          <input name="plateNumber" class="form-control" placeholder="مثال: أ ب ج 1234" required />
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
          <div class="form-group">
            <label>نوع المقبض</label>
            <select name="connectorType" class="form-control">
              <option value="CCS2">CCS2</option>
              <option value="Type2">Type2</option>
              <option value="CHAdeMO">CHAdeMO</option>
              <option value="Tesla-NACS">Tesla-NACS</option>
            </select>
          </div>
          <div class="form-group">
            <label>سعة البطارية (kWh)</label>
            <input name="batteryCapacityKWh" type="number" step="0.5" value="80" class="form-control ltr-num" required />
          </div>
        </div>
        <button type="submit" class="btn btn-primary btn-block">حفظ السيارة</button>
      </form>
      `
    );
    document.getElementById('add-veh-form').onsubmit = async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(e.target).entries());
      try {
        const added = await api.request('/api/driver/vehicles', { method: 'POST', body });
        state.selectedVehicleId = added.vehicleId;
        showToast('تمت إضافة سيارتك الكهربائية بنجاح!', 'success');
        closeSheet();
        renderScreen();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  function openPaymentMethodSheet() {
    const pm = state.driver.savedPaymentMethod;
    openSheet(
      'وسيلة الدفع المحفوظة',
      `
      ${
        pm
          ? `<div class="m-card" style="background:var(--teal-50);border-color:var(--teal-500)">
              <div style="font-size:12px;color:var(--teal-700)">البطاقة المحفوظة حالياً (Token آمن — لا يُحفظ رقم البطاقة)</div>
              <div style="font-weight:700;font-size:16px;margin-top:4px">${escapeHtml(pm.brand)} •••• ${pm.last4}</div>
              <div style="font-size:12px;color:var(--text-secondary)">تنتهي: ${pm.expiry} • <span class="ltr-num">${pm.token}</span></div>
              <button id="remove-pm-btn" class="btn btn-danger btn-sm" style="margin-top:10px">إزالة البطاقة</button>
            </div>`
          : ''
      }
      <form id="save-pm-form">
        <div class="form-group">
          <label>نوع البطاقة</label>
          <select name="brand" class="form-control">
            <option value="مدى / Visa">مدى / Visa</option>
            <option value="Mastercard">Mastercard</option>
            <option value="Apple Pay">Apple Pay</option>
          </select>
        </div>
        <div class="form-group">
          <label>آخر 4 أرقام أو رقم البطاقة (سيُحوّل إلى Token)</label>
          <input name="cardNumber" class="form-control ltr-num" placeholder="4242" required />
        </div>
        <div class="form-group">
          <label>تاريخ الانتهاء (MM/YY)</label>
          <input name="expiry" class="form-control ltr-num" placeholder="09/29" value="09/29" required />
        </div>
        <button type="submit" class="btn btn-primary btn-block">حفظ وسيلة الدفع بأمان</button>
      </form>
      `
    );
    if (document.getElementById('remove-pm-btn')) {
      document.getElementById('remove-pm-btn').onclick = async () => {
        try {
          await api.request('/api/driver/payment-method', { method: 'DELETE' });
          showToast('تمت إزالة وسيلة الدفع', 'success');
          closeSheet();
          renderScreen();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    }
    document.getElementById('save-pm-form').onsubmit = async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(e.target).entries());
      try {
        await api.request('/api/driver/payment-method', { method: 'POST', body });
        showToast('تم حفظ وسيلة الدفع بأمان', 'success');
        closeSheet();
        renderScreen();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  // Auto-resume driver session
  if (api.getToken()) {
    bootstrapApp();
  }
})();

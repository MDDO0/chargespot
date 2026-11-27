/**
 * ChargeSpot Admin Web Dashboard (Arabic RTL)
 * Implements US-03, US-07..11, US-18, US-26..35, US-37, US-38, US-39
 */
(function () {
  const {
    createApiClient,
    showToast,
    formatDateTime,
    formatSAR,
    statusBadge,
    escapeHtml,
    STATUS_AR,
  } = window.ChargeSpotShared;

  const api = createApiClient('chargespot_admin_token');

  const state = {
    admin: null,
    activeTab: 'overview',
    reportPeriod: 'weekly',
    stationQuery: '',
    driverQuery: '',
    reservationFilter: '',
  };

  const TAB_META = {
    overview: ['النظرة العامة للمنصة', 'إحصائيات المحطات النشطة، الإيرادات، نسب الإشغال والاستغلال واتجاهات الحجز'],
    stations: ['إدارة المحطات والشواحن', 'إنشاء وتعديل وأرشفة المحطات، تسجيل المنافذ، وتحديث الأسعار والحالات'],
    flagged: ['الشواحن المبلّغ عنها وخارج الخدمة', 'مراجعة الأعطال وإعادة تشغيل الشواحن بعد الصيانة'],
    reservations: ['إدارة الحجوزات ومهلة الحضور', 'متابعة الحجوزات وتحرير الشواحن تلقائياً عند تجاوز مهلة الـ 15 دقيقة'],
    drivers: ['إدارة حسابات السائقين', 'البحث في السائقين وإدارة حالة الوصول للمنصة'],
    reports: ['التقارير والتحليلات', 'تقارير الاستخدام والإيرادات اليومية والأسبوعية والشهرية وتحليل استغلال المحطات'],
    iot: ['محاكي حساسات IoT', 'إرسال قراءات محاكاة لحالة الشواحن والطاقة والأعطال بشكل مباشر'],
    history: ['السجل التاريخي للمحطات والشواحن', 'سجل تدقيق محفوظ لجميع التغييرات على المحطات والأسعار والحالات'],
    backups: ['النسخ الاحتياطي والاستعادة', 'إنشاء نسخ احتياطية فورية لقاعدة البيانات واستعادتها بأمان'],
  };

  // --- Modal Helpers ---
  const modalBackdrop = document.getElementById('modal-backdrop');
  const modalTitle = document.getElementById('modal-title');
  const modalBody = document.getElementById('modal-body');

  function openModal(title, htmlContent) {
    modalTitle.textContent = title;
    modalBody.innerHTML = htmlContent;
    modalBackdrop.classList.remove('hidden');
  }
  function closeModal() {
    modalBackdrop.classList.add('hidden');
    modalBody.innerHTML = '';
  }
  document.getElementById('modal-close-btn').addEventListener('click', closeModal);
  modalBackdrop.addEventListener('click', (e) => {
    if (e.target === modalBackdrop) closeModal();
  });

  // --- Authentication ---
  const loginView = document.getElementById('admin-login-view');
  const adminApp = document.getElementById('admin-app');

  async function enterDashboard() {
    loginView.classList.add('hidden');
    adminApp.classList.remove('hidden');
    if (state.admin) {
      document.getElementById('admin-name-label').textContent = state.admin.name;
    }
    await renderActiveTab();
  }

  document.getElementById('admin-login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const email = document.getElementById('admin-email').value.trim();
      const password = document.getElementById('admin-password').value;
      const res = await api.request('/api/auth/admin/login', {
        method: 'POST',
        body: { email, password },
      });
      api.setToken(res.token);
      state.admin = res.admin;
      localStorage.setItem('chargespot_admin_info', JSON.stringify(res.admin));
      showToast('مرحباً بك في لوحة تحكم ChargeSpot', 'success');
      await enterDashboard();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  document.getElementById('admin-logout-btn').addEventListener('click', () => {
    api.setToken(null);
    localStorage.removeItem('chargespot_admin_info');
    adminApp.classList.add('hidden');
    loginView.classList.remove('hidden');
    showToast('تم تسجيل الخروج بنجاح');
  });

  document.getElementById('admin-nav').addEventListener('click', (e) => {
    const btn = e.target.closest('.nav-item');
    if (!btn) return;
    state.activeTab = btn.dataset.tab;
    document.querySelectorAll('#admin-nav .nav-item').forEach((b) => b.classList.toggle('active', b === btn));
    renderActiveTab();
  });

  document.getElementById('refresh-tab-btn').addEventListener('click', () => renderActiveTab());

  async function renderActiveTab() {
    const [title, subtitle] = TAB_META[state.activeTab] || ['لوحة التحكم', ''];
    document.getElementById('page-title').textContent = title;
    document.getElementById('page-subtitle').textContent = subtitle;
    const container = document.getElementById('tab-container');
    container.innerHTML = `<div class="panel" style="text-align:center;color:var(--text-muted)">جاري تحميل البيانات...</div>`;

    try {
      // Update flagged counter pill in sidebar
      const dash = await api.request('/api/admin/dashboard');
      const pill = document.getElementById('flagged-count-pill');
      if (dash.flaggedChargers > 0) {
        pill.textContent = dash.flaggedChargers;
        pill.classList.remove('hidden');
      } else {
        pill.classList.add('hidden');
      }

      if (state.activeTab === 'overview') await renderOverview(container, dash);
      else if (state.activeTab === 'stations') await renderStations(container);
      else if (state.activeTab === 'flagged') await renderFlagged(container);
      else if (state.activeTab === 'reservations') await renderReservations(container);
      else if (state.activeTab === 'drivers') await renderDrivers(container);
      else if (state.activeTab === 'reports') await renderReports(container);
      else if (state.activeTab === 'iot') await renderIoTSimulator(container);
      else if (state.activeTab === 'history') await renderHistory(container);
      else if (state.activeTab === 'backups') await renderBackups(container);
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        api.setToken(null);
        adminApp.classList.add('hidden');
        loginView.classList.remove('hidden');
      }
      showToast(err.message, 'error');
      container.innerHTML = `<div class="panel" style="color:#B91C1C">${escapeHtml(err.message)}</div>`;
    }
  }

  // ==================== 1. OVERVIEW (US-26, US-27, US-28) ====================
  async function renderOverview(container, dash) {
    const [util, trends] = await Promise.all([
      api.request('/api/admin/analytics/utilization'),
      api.request('/api/admin/analytics/trends?days=10'),
    ]);

    const cStatus = dash.chargersByStatus;
    const maxVal = Math.max(1, ...trends.series.map((d) => d.total));

    const barsHtml = trends.series
      .map((d) => {
        const hOk = Math.round(((d.completed + d.confirmed) / maxVal) * 120);
        const hCancel = Math.round(((d.cancelled + d.expired) / maxVal) * 120);
        const shortDay = d.date.slice(5);
        return `
          <div style="display:flex;flex-direction:column;align-items:center;gap:6px;flex:1;min-width:34px">
            <div style="height:130px;display:flex;align-items:flex-end;gap:3px">
              <div title="مكتمل/مؤكد: ${d.completed + d.confirmed}" style="width:12px;height:${Math.max(4, hOk)}px;background:#0095A8;border-radius:4px 4px 0 0"></div>
              <div title="ملغي/منتهي: ${d.cancelled + d.expired}" style="width:12px;height:${Math.max(4, hCancel)}px;background:#EF4444;border-radius:4px 4px 0 0"></div>
            </div>
            <span class="ltr-num" style="font-size:11px;color:var(--text-muted)">${shortDay}</span>
          </div>
        `;
      })
      .join('');

    container.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card gradient">
          <div class="kpi-label">إجمالي الإيرادات المحصّلة</div>
          <div class="kpi-value ltr-num">${formatSAR(dash.totalRevenue)}</div>
          <div class="kpi-sub">اليوم: ${formatSAR(dash.dailyRevenue)} • ${dash.totalEnergyKWh} kWh</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">المحطات والمنافذ النشطة</div>
          <div class="kpi-value ltr-num">${dash.activeStations} <span style="font-size:15px;color:var(--text-muted)">/ ${dash.totalChargers} منفذ</span></div>
          <div class="kpi-sub">متاح: ${cStatus.Available} • مشغول: ${cStatus.Occupied} • محجوز: ${cStatus.Reserved}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">نسبة الإشغال والاستغلال</div>
          <div class="kpi-value ltr-num">${dash.utilizationRatePercent}%</div>
          <div class="kpi-sub">الإشغال اللحظي: ${dash.occupancyRatePercent}%</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">جلسات الشحن والسائقين</div>
          <div class="kpi-value ltr-num">${dash.totalSessions} <span style="font-size:15px;color:var(--text-muted)">جلسة</span></div>
          <div class="kpi-sub">نشطة الآن: ${dash.activeSessions} • السائقون: ${dash.activeDrivers}/${dash.totalDrivers}</div>
        </div>
      </div>

      <div class="two-col">
        <div class="panel">
          <div class="panel-header">
            <h3>اتجاهات الحجوزات والإلغاءات (آخر 10 أيام)</h3>
          </div>
          <div class="chart-legend">
            <span><i class="legend-dot" style="background:#0095A8"></i>مكتمل / مؤكد (${dash.reservationsByStatus.Completed + dash.reservationsByStatus.Confirmed})</span>
            <span><i class="legend-dot" style="background:#EF4444"></i>ملغي / منتهي المهلة (${dash.reservationsByStatus.Cancelled + dash.reservationsByStatus.Expired})</span>
          </div>
          <div style="display:flex;align-items:flex-end;gap:8px;padding-top:10px;border-bottom:1px solid var(--border-color);padding-bottom:8px">
            ${barsHtml}
          </div>
        </div>

        <div class="panel">
          <div class="panel-header">
            <h3>استغلال المحطات</h3>
          </div>
          <div style="display:flex;flex-direction:column;gap:14px">
            ${util.stations
              .map(
                (s) => `
              <div>
                <div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:5px">
                  <strong>${escapeHtml(s.stationName)}</strong>
                  <span class="ltr-num">${s.utilizationRatePercent}% (${s.sessionCount} جلسة)</span>
                </div>
                <div class="bar-track"><div class="bar-fill" style="width:${s.utilizationRatePercent}%"></div></div>
                <div style="font-size:11.5px;color:var(--text-muted);margin-top:3px">
                  إشغال حالي: ${s.occupancyRatePercent}% • الإيراد: ${formatSAR(s.totalRevenue)} • الطاقة: ${s.totalEnergyKWh} kWh
                </div>
              </div>
            `
              )
              .join('')}
          </div>
        </div>
      </div>
    `;
  }

  // ==================== 2. STATIONS & CHARGERS (US-07..10) ====================
  async function renderStations(container) {
    const res = await api.request(`/api/admin/stations?q=${encodeURIComponent(state.stationQuery)}`);
    container.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <div class="toolbar">
            <input id="station-search-input" class="form-control" style="width:260px" placeholder="ابحث باسم المحطة أو العنوان..." value="${escapeHtml(state.stationQuery)}" />
            <button id="station-search-btn" class="btn btn-soft btn-sm">بحث</button>
          </div>
          <button id="add-station-btn" class="btn btn-primary">+ إضافة محطة جديدة</button>
        </div>

        <div>
          ${
            res.items.length === 0
              ? '<p style="text-align:center;color:var(--text-muted)">لا توجد محطات مطابقة</p>'
              : res.items
                  .map(
                    (st) => `
            <div class="station-card">
              <div class="station-head">
                <div>
                  <strong style="font-size:16px">${escapeHtml(st.name)}</strong>
                  <div class="station-meta">📍 ${escapeHtml(st.address)} — ${escapeHtml(st.city)} • 🕒 ${escapeHtml(st.operatingHours)} • <span class="ltr-num">(${st.latitude}, ${st.longitude})</span></div>
                </div>
                <div class="toolbar">
                  <button class="btn btn-soft btn-sm" data-action="add-charger" data-id="${st.stationId}">+ إضافة منفذ شحن</button>
                  <button class="btn btn-outline btn-sm" data-action="edit-station" data-id="${st.stationId}">تعديل المحطة</button>
                  <button class="btn btn-danger btn-sm" data-action="delete-station" data-id="${st.stationId}">أرشفة</button>
                </div>
              </div>

              <div class="charger-grid">
                ${
                  st.chargers.length === 0
                    ? '<div style="color:var(--text-muted);font-size:13px">لا توجد منافذ شحن مسجلة بعد</div>'
                    : st.chargers
                        .map(
                          (ch) => `
                  <div class="charger-tile ${ch.isFlagged ? 'flagged' : ''}">
                    <div class="charger-tile-top">
                      <strong class="ltr-num">${escapeHtml(ch.portCode)}</strong>
                      ${statusBadge(ch.status, ch.isFlagged)}
                    </div>
                    <div style="font-size:13px;color:var(--text-secondary)">
                      المقبض: <strong>${ch.connectorType}</strong> • النوع: <strong>${ch.chargingType}</strong> (${ch.powerKw} kW)
                    </div>
                    <div style="font-size:13.5px;font-weight:700;color:var(--teal-800)">
                      السعر: <span class="ltr-num">${ch.pricePerKWh}</span> ر.س / kWh
                    </div>
                    ${ch.flagReason ? `<div style="font-size:12px;color:#B91C1C">⚠️ ${escapeHtml(ch.flagReason)}</div>` : ''}
                    <div class="charger-actions">
                      <select class="form-control" style="padding:5px 8px;font-size:12px;width:auto" data-action="change-status" data-id="${ch.chargerId}">
                        ${['Available', 'Occupied', 'Reserved', 'OutOfService']
                          .map((s) => `<option value="${s}" ${ch.status === s ? 'selected' : ''}>${STATUS_AR[s]}</option>`)
                          .join('')}
                      </select>
                      <button class="btn btn-soft btn-sm" data-action="edit-charger" data-id="${ch.chargerId}">تعديل السعر/المواصفات</button>
                      <button class="btn btn-danger btn-sm" data-action="flag-charger" data-id="${ch.chargerId}" data-flagged="${ch.isFlagged}">${ch.isFlagged ? 'رفع البلاغ' : 'إبلاغ عطل'}</button>
                    </div>
                  </div>
                `
                        )
                        .join('')
                }
              </div>
            </div>
          `
                  )
                  .join('')
          }
        </div>
      </div>
    `;

    const stationMap = new Map(res.items.map((s) => [s.stationId, s]));
    const chargerMap = new Map();
    res.items.forEach((s) => s.chargers.forEach((c) => chargerMap.set(c.chargerId, c)));

    document.getElementById('station-search-btn').onclick = () => {
      state.stationQuery = document.getElementById('station-search-input').value.trim();
      renderActiveTab();
    };
    document.getElementById('add-station-btn').onclick = () => openStationFormModal();

    container.querySelectorAll('[data-action="edit-station"]').forEach((btn) => {
      btn.onclick = () => openStationFormModal(stationMap.get(btn.dataset.id));
    });
    container.querySelectorAll('[data-action="delete-station"]').forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm('هل تريد أرشفة هذه المحطة؟ سيتم حفظ سجلاتها التاريخية.')) return;
        try {
          await api.request(`/api/admin/stations/${btn.dataset.id}`, { method: 'DELETE' });
          showToast('تمت أرشفة المحطة مع حفظ السجل التاريخي', 'success');
          renderActiveTab();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
    container.querySelectorAll('[data-action="add-charger"]').forEach((btn) => {
      btn.onclick = () => openChargerFormModal(btn.dataset.id, null);
    });
    container.querySelectorAll('[data-action="edit-charger"]').forEach((btn) => {
      const ch = chargerMap.get(btn.dataset.id);
      btn.onclick = () => openChargerFormModal(ch.stationId, ch);
    });
    container.querySelectorAll('[data-action="change-status"]').forEach((sel) => {
      sel.onchange = async () => {
        try {
          await api.request(`/api/admin/chargers/${sel.dataset.id}/status`, {
            method: 'PATCH',
            body: { status: sel.value },
          });
          showToast('تم تحديث حالة الشاحن وتسجيلها في السجل التاريخي', 'success');
          renderActiveTab();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
    container.querySelectorAll('[data-action="flag-charger"]').forEach((btn) => {
      btn.onclick = async () => {
        const isCurrentlyFlagged = btn.dataset.flagged === 'true';
        const reason = isCurrentlyFlagged ? null : prompt('أدخل سبب إخراج الشاحن من الخدمة / البلاغ:', 'تحتاج صيانة فنية');
        if (!isCurrentlyFlagged && reason === null) return;
        try {
          await api.request(`/api/admin/chargers/${btn.dataset.id}/flag`, {
            method: 'PATCH',
            body: { isFlagged: !isCurrentlyFlagged, flagReason: reason },
          });
          showToast(isCurrentlyFlagged ? 'تمت إعادة الشاحن للخدمة' : 'تم الإبلاغ عن الشاحن وإخراجه من الخدمة', 'success');
          renderActiveTab();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
  }

  function openStationFormModal(station = null) {
    openModal(
      station ? 'تعديل بيانات المحطة' : 'إضافة محطة شحن جديدة',
      `
      <form id="station-modal-form">
        <div class="form-group">
          <label>اسم المحطة</label>
          <input name="name" class="form-control" value="${escapeHtml(station?.name || '')}" required />
        </div>
        <div class="form-group">
          <label>العنوان التفصيلي</label>
          <input name="address" class="form-control" value="${escapeHtml(station?.address || '')}" required />
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>المدينة</label>
            <input name="city" class="form-control" value="${escapeHtml(station?.city || 'الرياض')}" required />
          </div>
          <div class="form-group">
            <label>ساعات العمل</label>
            <input name="operatingHours" class="form-control" value="${escapeHtml(station?.operatingHours || '24/7')}" required />
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>خط العرض (Latitude)</label>
            <input name="latitude" type="number" step="0.0001" class="form-control ltr-num" value="${station?.latitude ?? 24.8129}" required />
          </div>
          <div class="form-group">
            <label>خط الطول (Longitude)</label>
            <input name="longitude" type="number" step="0.0001" class="form-control ltr-num" value="${station?.longitude ?? 46.7014}" required />
          </div>
        </div>
        <button type="submit" class="btn btn-primary btn-block">${station ? 'حفظ التعديلات' : 'إنشاء المحطة'}</button>
      </form>
      `
    );
    document.getElementById('station-modal-form').onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = Object.fromEntries(fd.entries());
      try {
        if (station) {
          await api.request(`/api/admin/stations/${station.stationId}`, { method: 'PUT', body });
          showToast('تم تحديث المحطة بنجاح', 'success');
        } else {
          await api.request('/api/admin/stations', { method: 'POST', body });
          showToast('تم إنشاء المحطة بنجاح', 'success');
        }
        closeModal();
        renderActiveTab();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  function openChargerFormModal(stationId, charger = null) {
    openModal(
      charger ? `تعديل منفذ الشحن (${charger.portCode})` : 'تسجيل منفذ شحن جديد',
      `
      <form id="charger-modal-form">
        ${
          charger
            ? ''
            : `<div class="form-group">
                <label>رمز المنفذ الفريد (QR / Port Code)</label>
                <input name="portCode" class="form-control ltr-num" placeholder="مثال: RYD-DC-05" required />
              </div>`
        }
        <div class="form-row">
          <div class="form-group">
            <label>نوع المقبض (Connector)</label>
            <select name="connectorType" class="form-control">
              ${['CCS2', 'Type2', 'CHAdeMO', 'Tesla-NACS']
                .map((c) => `<option value="${c}" ${charger?.connectorType === c ? 'selected' : ''}>${c}</option>`)
                .join('')}
            </select>
          </div>
          <div class="form-group">
            <label>نوع الشحن</label>
            <select name="chargingType" class="form-control">
              <option value="DC" ${charger?.chargingType === 'DC' ? 'selected' : ''}>DC — شحن سريع</option>
              <option value="AC" ${charger?.chargingType === 'AC' ? 'selected' : ''}>AC — شحن عادي</option>
            </select>
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>القدرة (kW)</label>
            <input name="powerKw" type="number" step="1" class="form-control ltr-num" value="${charger?.powerKw ?? 120}" required />
          </div>
          <div class="form-group">
            <label>السعر (ريال / kWh)</label>
            <input name="pricePerKWh" type="number" step="0.05" class="form-control ltr-num" value="${charger?.pricePerKWh ?? 1.45}" required />
          </div>
        </div>
        <button type="submit" class="btn btn-primary btn-block">${charger ? 'حفظ المواصفات والسعر' : 'تسجيل المنفذ'}</button>
      </form>
      `
    );
    document.getElementById('charger-modal-form').onsubmit = async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(e.target).entries());
      try {
        if (charger) {
          await api.request(`/api/admin/chargers/${charger.chargerId}`, { method: 'PUT', body });
          showToast('تم تحديث مواصفات وسعر الشاحن', 'success');
        } else {
          await api.request(`/api/admin/stations/${stationId}/chargers`, { method: 'POST', body });
          showToast('تم تسجيل منفذ الشحن الجديد', 'success');
        }
        closeModal();
        renderActiveTab();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  // ==================== 3. FLAGGED / OUT OF SERVICE (US-30) ====================
  async function renderFlagged(container) {
    const res = await api.request('/api/admin/chargers/flagged');
    container.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <h3>قائمة الشواحن المبلّغ عنها أو خارج الخدمة (${res.chargers.length})</h3>
        </div>
        ${
          res.chargers.length === 0
            ? '<p style="text-align:center;color:#047857;font-weight:600">✅ ممتاز! جميع الشواحن تعمل بشكل سليم ولا توجد أعطال حالياً.</p>'
            : `<div class="table-wrap"><table>
                <thead><tr><th>رمز المنفذ</th><th>المحطة</th><th>المقبض</th><th>الحالة</th><th>سبب العطل / البلاغ</th><th>إجراء</th></tr></thead>
                <tbody>
                  ${res.chargers
                    .map(
                      (c) => `
                    <tr>
                      <td><strong class="ltr-num">${escapeHtml(c.portCode)}</strong></td>
                      <td>${escapeHtml(c.stationName)}</td>
                      <td>${c.connectorType} (${c.chargingType})</td>
                      <td>${statusBadge(c.status, c.isFlagged)}</td>
                      <td>${escapeHtml(c.flagReason || 'خارج الخدمة يدوياً')}</td>
                      <td><button class="btn btn-primary btn-sm" data-restore="${c.chargerId}">✅ إعادة للخدمة</button></td>
                    </tr>
                  `
                    )
                    .join('')}
                </tbody>
              </table></div>`
        }
      </div>
    `;
    container.querySelectorAll('[data-restore]').forEach((btn) => {
      btn.onclick = async () => {
        try {
          await api.request(`/api/admin/chargers/${btn.dataset.restore}/flag`, {
            method: 'PATCH',
            body: { isFlagged: false },
          });
          showToast('تمت إعادة الشاحن إلى حالة (متاح) بنجاح', 'success');
          renderActiveTab();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
  }

  // ==================== 4. RESERVATIONS & NO-SHOW EXPIRY (US-18) ====================
  async function renderReservations(container) {
    const res = await api.request(`/api/admin/reservations?status=${encodeURIComponent(state.reservationFilter)}`);
    container.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <div class="segmented">
            ${[
              ['', 'الكل'],
              ['Confirmed', 'مؤكد'],
              ['Completed', 'مكتمل'],
              ['Cancelled', 'ملغي'],
              ['Expired', 'منتهي المهلة'],
            ]
              .map(([v, label]) => `<button class="${state.reservationFilter === v ? 'active' : ''}" data-rfilter="${v}">${label}</button>`)
              .join('')}
          </div>
          <button id="expire-noshows-btn" class="btn btn-primary btn-sm">⏱️ فحص وتحرير المتأخرين (+15 دقيقة)</button>
        </div>

        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>رمز الحجز</th><th>السائق والمركبة</th><th>المحطة والمنفذ</th><th>فترة الحجز</th><th>مهلة الحضور</th><th>الحالة</th><th>إجراء</th></tr>
            </thead>
            <tbody>
              ${res.items
                .map(
                  (r) => `
                <tr>
                  <td><strong class="ltr-num">${escapeHtml(r.bookingCode)}</strong></td>
                  <td>${escapeHtml(r.driverName)}<div style="font-size:12px;color:var(--text-muted)">${escapeHtml(r.vehicleLabel)} (${escapeHtml(r.plateNumber)})</div></td>
                  <td>${escapeHtml(r.stationName)}<div style="font-size:12px;color:var(--text-muted)" class="ltr-num">${escapeHtml(r.portCode)} • ${r.connectorType}</div></td>
                  <td>${formatDateTime(r.startTime)} ← ${formatDateTime(r.endTime)}</td>
                  <td>${formatDateTime(r.checkinDeadline)}</td>
                  <td>${statusBadge(r.status)}</td>
                  <td>
                    ${
                      r.status === 'Confirmed' && !r.sessionId
                        ? `<button class="btn btn-danger btn-sm" data-release="${r.reservationId}">تحرير الشاحن</button>`
                        : '<span style="color:var(--text-muted);font-size:12px">—</span>'
                    }
                  </td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelectorAll('[data-rfilter]').forEach((b) => {
      b.onclick = () => {
        state.reservationFilter = b.dataset.rfilter;
        renderActiveTab();
      };
    });
    document.getElementById('expire-noshows-btn').onclick = async () => {
      try {
        const out = await api.request('/api/admin/reservations/expire-noshows', { method: 'POST', body: {} });
        showToast(`تم فحص الحجوزات وتحرير (${out.expiredCount}) حجز متأخر`, 'success');
        renderActiveTab();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
    container.querySelectorAll('[data-release]').forEach((b) => {
      b.onclick = async () => {
        try {
          await api.request(`/api/admin/reservations/${b.dataset.release}/release`, { method: 'POST', body: {} });
          showToast('تم إلغاء الحجز لعدم الحضور وتحرير الشاحن', 'success');
          renderActiveTab();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
  }

  // ==================== 5. DRIVERS MANAGEMENT (US-29, US-39) ====================
  async function renderDrivers(container) {
    const res = await api.request(`/api/admin/drivers?q=${encodeURIComponent(state.driverQuery)}&page=1&pageSize=50`);
    container.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <h3>حسابات السائقين المسجلين (${res.total})</h3>
          <div class="toolbar">
            <input id="driver-search-input" class="form-control" style="width:250px" placeholder="بحث بالاسم أو البريد أو الجوال..." value="${escapeHtml(state.driverQuery)}" />
            <button id="driver-search-btn" class="btn btn-soft btn-sm">بحث</button>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>السائق</th><th>التواصل</th><th>المركبات</th><th>الحجوزات</th><th>إجمالي الإنفاق</th><th>وسيلة الدفع</th><th>الحالة</th><th>إجراء</th></tr>
            </thead>
            <tbody>
              ${res.items
                .map(
                  (d) => `
                <tr>
                  <td><strong>${escapeHtml(d.name)}</strong></td>
                  <td><div class="ltr-num">${escapeHtml(d.email)}</div><div class="ltr-num" style="font-size:12px;color:var(--text-muted)">${escapeHtml(d.phone || '—')}</div></td>
                  <td class="ltr-num">${d.vehicleCount}</td>
                  <td class="ltr-num">${d.reservationCount}</td>
                  <td class="ltr-num">${formatSAR(d.totalSpent)}</td>
                  <td>${d.savedPaymentMethod ? `${escapeHtml(d.savedPaymentMethod.brand)} ••${d.savedPaymentMethod.last4}` : 'غير مضافة'}</td>
                  <td>${statusBadge(d.accountStatus)}</td>
                  <td>
                    <button class="btn ${d.accountStatus === 'Active' ? 'btn-danger' : 'btn-primary'} btn-sm"
                      data-toggle-driver="${d.driverId}" data-next="${d.accountStatus === 'Active' ? 'Suspended' : 'Active'}">
                      ${d.accountStatus === 'Active' ? 'إيقاف الحساب' : 'تفعيل الحساب'}
                    </button>
                  </td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
    document.getElementById('driver-search-btn').onclick = () => {
      state.driverQuery = document.getElementById('driver-search-input').value.trim();
      renderActiveTab();
    };
    container.querySelectorAll('[data-toggle-driver]').forEach((b) => {
      b.onclick = async () => {
        try {
          await api.request(`/api/admin/drivers/${b.dataset.toggleDriver}/status`, {
            method: 'PATCH',
            body: { accountStatus: b.dataset.next },
          });
          showToast('تم تحديث حالة حساب السائق', 'success');
          renderActiveTab();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
  }

  // ==================== 6. REPORTS & UTILIZATION (US-31..34) ====================
  async function renderReports(container) {
    const [rep, util] = await Promise.all([
      api.request(`/api/admin/reports?period=${state.reportPeriod}`),
      api.request('/api/admin/analytics/utilization'),
    ]);
    const s = rep.summary;

    container.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <div class="segmented">
            <button class="${state.reportPeriod === 'daily' ? 'active' : ''}" data-period="daily">تقرير يومي</button>
            <button class="${state.reportPeriod === 'weekly' ? 'active' : ''}" data-period="weekly">تقرير أسبوعي</button>
            <button class="${state.reportPeriod === 'monthly' ? 'active' : ''}" data-period="monthly">تقرير شهري</button>
          </div>
          <button id="export-csv-btn" class="btn btn-primary btn-sm">⬇️ تصدير التقرير (CSV)</button>
        </div>

        <div class="kpi-grid" style="margin-bottom:20px">
          <div class="kpi-card">
            <div class="kpi-label">عدد الجلسات</div>
            <div class="kpi-value ltr-num">${s.totalSessions}</div>
            <div class="kpi-sub">إجمالي الحجوزات: ${s.totalReservations}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">الطاقة المسلّمة</div>
            <div class="kpi-value ltr-num">${s.totalEnergyKWh} kWh</div>
            <div class="kpi-sub">معدل الإلغاء/التأخر: ${s.cancellationAndNoShowRatePercent}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">قيمة الفواتير</div>
            <div class="kpi-value ltr-num">${formatSAR(s.billedAmount)}</div>
            <div class="kpi-sub">المحصّل فعلياً: ${formatSAR(s.collectedRevenue)}</div>
          </div>
        </div>

        <h4 style="margin:0 0 10px">توزيع الاستخدام والإيرادات حسب المحطة</h4>
        <div class="table-wrap">
          <table>
            <thead><tr><th>المحطة</th><th>الجلسات</th><th>الطاقة (kWh)</th><th>الإيرادات</th></tr></thead>
            <tbody>
              ${rep.byStation
                .map(
                  (row) => `
                <tr>
                  <td><strong>${escapeHtml(row.stationName)}</strong></td>
                  <td class="ltr-num">${row.sessions}</td>
                  <td class="ltr-num">${row.energyKWh}</td>
                  <td class="ltr-num"><strong>${formatSAR(row.revenue)}</strong></td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <h3>تحليل استغلال كل منفذ شحن</h3>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>المنفذ</th><th>المحطة</th><th>المقبض</th><th>الحالة</th><th>الجلسات</th><th>الطاقة</th><th>الاستغلال</th></tr></thead>
            <tbody>
              ${util.chargers
                .map(
                  (c) => `
                <tr>
                  <td class="ltr-num"><strong>${escapeHtml(c.portCode)}</strong></td>
                  <td>${escapeHtml(c.stationName)}</td>
                  <td>${c.connectorType} (${c.chargingType})</td>
                  <td>${statusBadge(c.status)}</td>
                  <td class="ltr-num">${c.sessionCount}</td>
                  <td class="ltr-num">${c.totalEnergyKWh} kWh</td>
                  <td style="min-width:120px">
                    <div style="font-size:12px" class="ltr-num">${c.utilizationRatePercent}%</div>
                    <div class="bar-track"><div class="bar-fill" style="width:${c.utilizationRatePercent}%"></div></div>
                  </td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelectorAll('[data-period]').forEach((b) => {
      b.onclick = () => {
        state.reportPeriod = b.dataset.period;
        renderActiveTab();
      };
    });
    document.getElementById('export-csv-btn').onclick = async () => {
      try {
        const csv = await api.request(`/api/admin/reports?period=${state.reportPeriod}&format=csv`);
        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `chargespot_${state.reportPeriod}_report.csv`;
        a.click();
        URL.revokeObjectURL(url);
        showToast('تم تحميل ملف التقرير CSV بنجاح', 'success');
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  // ==================== 7. SIMULATED IoT SENSOR PANEL (US-35) ====================
  async function renderIoTSimulator(container) {
    const [chRes, evRes] = await Promise.all([
      api.request('/api/admin/chargers'),
      api.request('/api/admin/iot/events?limit=20'),
    ]);

    container.innerHTML = `
      <div class="two-col">
        <div class="panel">
          <div class="panel-header"><h3>إرسال قراءة حساس IoT محاكاة</h3></div>
          <form id="iot-sim-form">
            <div class="form-group">
              <label>اختر الشاحن المستهدف</label>
              <select name="chargerId" class="form-control" required>
                ${chRes.chargers
                  .map((c) => `<option value="${c.chargerId}">${escapeHtml(c.portCode)} — ${escapeHtml(c.stationName)} (${STATUS_AR[c.status]})</option>`)
                  .join('')}
              </select>
            </div>
            <div class="form-row">
              <div class="form-group">
                <label>الحالة المرسلة من الحساس</label>
                <select name="status" class="form-control">
                  <option value="Available">Available — متاح</option>
                  <option value="Occupied">Occupied — مشغول / يشحن</option>
                  <option value="Reserved">Reserved — محجوز</option>
                  <option value="OutOfService">OutOfService — خارج الخدمة</option>
                </select>
              </div>
              <div class="form-group">
                <label>زيادة الطاقة المقاسة (kWh)</label>
                <input name="energyDeltaKWh" type="number" step="0.5" min="0" value="0" class="form-control ltr-num" />
              </div>
            </div>
            <div class="form-group">
              <label>رسالة عطل حساس (اختياري — يُخرج الشاحن من الخدمة تلقائياً)</label>
              <input name="sensorFault" class="form-control" placeholder="اتركه فارغاً إذا كان الحساس سليماً..." />
            </div>
            <button type="submit" class="btn btn-primary btn-block">📡 بث إشارة IoT الآن</button>
          </form>
        </div>

        <div class="panel">
          <div class="panel-header"><h3>سجل إشارات IoT الأخيرة</h3></div>
          ${
            evRes.events.length === 0
              ? '<p style="color:var(--text-muted);text-align:center">لم يتم استلام إشارات IoT يدوية بعد — جرّب إرسال قراءة من النموذج.</p>'
              : `<div class="table-wrap"><table>
                  <thead><tr><th>المنفذ</th><th>الحالة</th><th>الطاقة</th><th>العطل</th><th>الوقت</th></tr></thead>
                  <tbody>
                    ${evRes.events
                      .map(
                        (ev) => `
                      <tr>
                        <td class="ltr-num"><strong>${escapeHtml(ev.portCode)}</strong></td>
                        <td>${statusBadge(ev.reportedStatus)}</td>
                        <td class="ltr-num">+${ev.energyDeltaKWh} kWh</td>
                        <td>${escapeHtml(ev.sensorFault || '—')}</td>
                        <td>${formatDateTime(ev.receivedAt)}</td>
                      </tr>
                    `
                      )
                      .join('')}
                  </tbody>
                </table></div>`
          }
        </div>
      </div>
    `;

    document.getElementById('iot-sim-form').onsubmit = async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(e.target).entries());
      body.energyDeltaKWh = Number(body.energyDeltaKWh || 0);
      if (!body.sensorFault) delete body.sensorFault;
      try {
        await api.request('/api/iot/telemetry', { method: 'POST', body });
        showToast('تمت معالجة إشارة IoT وتحديث حالة الشاحن بنجاح', 'success');
        renderActiveTab();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
  }

  // ==================== 8. HISTORICAL RECORDS (US-11) ====================
  async function renderHistory(container) {
    const res = await api.request('/api/admin/history?limit=80');
    container.innerHTML = `
      <div class="panel">
        <div class="panel-header"><h3>سجل التغييرات التاريخية للمحطات والشواحن</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>النوع</th><th>العملية</th><th>المنفّذ</th><th>التفاصيل</th><th>التاريخ</th></tr></thead>
            <tbody>
              ${res.history
                .map(
                  (h) => `
                <tr>
                  <td><span class="badge badge-occupied">${h.entityType === 'STATION' ? 'محطة' : 'شاحن'}</span></td>
                  <td><strong>${escapeHtml(h.action)}</strong></td>
                  <td>${escapeHtml(h.actorRole || 'SYSTEM')}</td>
                  <td style="font-size:12.5px;color:var(--text-secondary)">${escapeHtml(JSON.stringify(h.details))}</td>
                  <td>${formatDateTime(h.createdAt)}</td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ==================== 9. BACKUP & RECOVERY (US-37) ====================
  async function renderBackups(container) {
    const res = await api.request('/api/admin/backups');
    container.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <h3>النسخ الاحتياطية لقاعدة البيانات</h3>
          <button id="create-backup-btn" class="btn btn-primary">💾 إنشاء نسخة احتياطية الآن</button>
        </div>
        ${
          res.backups.length === 0
            ? '<p style="text-align:center;color:var(--text-muted)">لا توجد نسخ احتياطية بعد — اضغط الزر أعلاه لإنشاء أول نسخة.</p>'
            : `<div class="table-wrap"><table>
                <thead><tr><th>اسم الملف</th><th>الحجم</th><th>تاريخ الإنشاء</th><th>استعادة</th></tr></thead>
                <tbody>
                  ${res.backups
                    .map(
                      (b) => `
                    <tr>
                      <td class="ltr-num"><strong>${escapeHtml(b.filename)}</strong></td>
                      <td class="ltr-num">${(b.sizeBytes / 1024).toFixed(1)} KB</td>
                      <td>${formatDateTime(b.createdAt)}</td>
                      <td><button class="btn btn-outline btn-sm" data-restore-bk="${escapeHtml(b.filename)}">♻️ استعادة هذه النسخة</button></td>
                    </tr>
                  `
                    )
                    .join('')}
                </tbody>
              </table></div>`
        }
      </div>
    `;

    document.getElementById('create-backup-btn').onclick = async () => {
      try {
        await api.request('/api/admin/backups', { method: 'POST', body: { label: 'manual' } });
        showToast('تم إنشاء النسخة الاحتياطية بنجاح', 'success');
        renderActiveTab();
      } catch (err) {
        showToast(err.message, 'error');
      }
    };
    container.querySelectorAll('[data-restore-bk]').forEach((b) => {
      b.onclick = async () => {
        if (!confirm('سيتم أخذ نسخة أمان تلقائية ثم استعادة قاعدة البيانات لهذه النقطة. هل تواصل؟')) return;
        try {
          await api.request(`/api/admin/backups/${encodeURIComponent(b.dataset.restoreBk)}/restore`, { method: 'POST', body: {} });
          showToast('تمت استعادة قاعدة البيانات بنجاح!', 'success');
          renderActiveTab();
        } catch (err) {
          showToast(err.message, 'error');
        }
      };
    });
  }

  // Auto-resume session if token exists
  const savedInfo = localStorage.getItem('chargespot_admin_info');
  if (api.getToken() && savedInfo) {
    try {
      state.admin = JSON.parse(savedInfo);
      enterDashboard();
    } catch {
      api.setToken(null);
    }
  }
})();

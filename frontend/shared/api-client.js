/**
 * Shared ChargeSpot REST API Client & Arabic Formatters
 * Used by both Driver Mobile App (/driver) and Admin Web Dashboard (/admin)
 */
(function (global) {
  const STATUS_AR = {
    Available: 'متاح',
    Occupied: 'قيد الشحن',
    Reserved: 'محجوز',
    OutOfService: 'خارج الخدمة',
    Confirmed: 'مؤكد',
    Cancelled: 'ملغي',
    Expired: 'منتهي المهلة',
    Completed: 'مكتمل',
    Active: 'نشط',
    Suspended: 'موقوف',
    Pending: 'قيد المعالجة',
    Succeeded: 'مدفوع',
    Failed: 'فشل الدفع',
  };

  const END_REASON_AR = {
    AUTO_BATTERY_FULL: 'توقف تلقائي — امتلاء البطارية 100%',
    AUTO_END_TIME_REACHED: 'توقف تلقائي — انتهاء وقت الحجز',
    DRIVER_STOPPED: 'إيقاف يدوي بواسطة السائق',
    IOT_SENSOR_FAULT: 'توقف وقائي — تنبيه حساس IoT',
  };

  function createApiClient(tokenStorageKey) {
    return {
      getToken() {
        return localStorage.getItem(tokenStorageKey);
      },
      setToken(token) {
        if (token) localStorage.setItem(tokenStorageKey, token);
        else localStorage.removeItem(tokenStorageKey);
      },
      async request(path, options = {}) {
        const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
        const token = this.getToken();
        if (token) headers['Authorization'] = `Bearer ${token}`;

        const res = await fetch(path, {
          method: options.method || 'GET',
          headers,
          body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
        });

        const ctype = res.headers.get('Content-Type') || '';
        const data = ctype.includes('application/json') ? await res.json() : await res.text();
        if (!res.ok) {
          const msg = (data && data.error) ? data.error : `خطأ في الاتصال (${res.status})`;
          const err = new Error(msg);
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      },
    };
  }

  function showToast(message, type = 'info') {
    let container = document.getElementById('toast-container');
    if (!container) {
      container = document.createElement('div');
      container.id = 'toast-container';
      container.className = 'toast-container';
      document.body.appendChild(container);
    }
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transition = 'opacity 0.25s ease';
      setTimeout(() => toast.remove(), 260);
    }, 3400);
  }

  function formatTimeOnly(iso) {
    if (!iso) return '—';
    try {
      const d = new Date(iso);
      if (isNaN(d.getTime())) return iso;
      const hours24 = d.getHours();
      const minutes = String(d.getMinutes()).padStart(2, '0');
      const period = hours24 < 12 ? 'ص' : 'م';
      const hours12 = hours24 % 12 === 0 ? 12 : hours24 % 12;
      return `${hours12}:${minutes} ${period}`;
    } catch {
      return iso;
    }
  }

  function formatDateTime(iso) {
    if (!iso) return '—';
    try {
      const d = new Date(iso);
      if (isNaN(d.getTime())) return iso;
      const datePart = d.toLocaleDateString('ar-SA', { month: 'short', day: 'numeric' });
      return `${datePart}، ${formatTimeOnly(iso)}`;
    } catch {
      return iso;
    }
  }

  function getTimePeriod(iso) {
    const d = new Date(iso);
    return !isNaN(d.getTime()) && d.getHours() < 12 ? 'am' : 'pm';
  }

  function formatSAR(amount) {
    return `${Number(amount || 0).toFixed(2)} ر.س`;
  }

  function statusBadge(status, extraFlagged = false) {
    if (extraFlagged) {
      return `<span class="badge badge-flagged">⚠️ مبلّغ عنه / خارج الخدمة</span>`;
    }
    const cls = `badge-${String(status || '').toLowerCase()}`;
    return `<span class="badge ${cls}">${STATUS_AR[status] || status}</span>`;
  }

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  global.ChargeSpotShared = {
    STATUS_AR,
    END_REASON_AR,
    createApiClient,
    showToast,
    formatDateTime,
    formatTimeOnly,
    getTimePeriod,
    formatSAR,
    statusBadge,
    escapeHtml,
  };
})(window);

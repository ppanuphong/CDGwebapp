/* โหมด "จุดเสี่ยง" — ยก dashboard พยากรณ์ความเสี่ยงเข้ามาไว้ในเว็บแผนที่
 *
 * แนวคิด: ผู้ใช้เลื่อน slider สภาพอากาศและเวลา แล้วเห็นจุดเสี่ยงทั่วแผนที่
 * เปลี่ยนสีทันที พร้อมสรุปตัวเลขและอันดับจุดที่เสี่ยงที่สุดในกรอบที่มองอยู่
 *
 * ไฟล์นี้เป็นเจ้าของ "พารามิเตอร์สถานการณ์" แต่เพียงผู้เดียว ส่วนอื่นที่ต้องใช้
 * (เช่นการดึงจุดเสี่ยงตอนเลื่อนแผนที่) เรียก ``Forecast.params()`` เอา
 * จึงมั่นใจได้ว่าทุกอย่างบนจอคำนวณจากสถานการณ์เดียวกันเสมอ
 */
window.Forecast = (function () {
  const CFG = window.APP_CONFIG;
  const U = window.Utils;
  const { $, escapeHtml } = U;

  const DEBOUNCE_MS = 250;

  // ชุดสถานการณ์สำเร็จรูป (ตรงกับที่ใช้ใน Streamlit dashboard)
  const PRESETS = {
    'ฟ้าใส': { rain: 0, visKm: 20, temp: 31 },
    'ฝนปรอย': { rain: 2, visKm: 12, temp: 28 },
    'ฝนหนัก': { rain: 15, visKm: 3, temp: 26 },
    'หมอกจัด': { rain: 0, visKm: 0.8, temp: 22 },
    'พายุ': { rain: 35, visKm: 0.5, temp: 24 },
  };

  const state = {
    active: false,
    rain: 0,
    visKm: 20,
    temp: 30,
    hour: new Date().getHours(),
    holiday: false,
    minScore: 25,
    lastData: null,
    loading: false,
  };

  let timer = null;

  /* ---------- พารามิเตอร์ที่ส่งให้ API ---------- */

  /** เวลาที่จะใช้คำนวณ — ถ้าเลือกจำลองเทศกาลจะย้ายวันไปสงกรานต์ */
  function timestamp() {
    const now = new Date();
    const d = state.holiday
      ? new Date(now.getFullYear(), 3, 13, state.hour)  // 13 เมษายน = สงกรานต์
      : new Date(now.getFullYear(), now.getMonth(), now.getDate(), state.hour);

    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00:00`;
  }

  /** พารามิเตอร์สถานการณ์ปัจจุบัน ใช้ร่วมกันทั้งแผนที่และแผง HUD */
  function params() {
    if (!state.active) return {};   // โหมดแผนที่ปกติ ใช้สภาพอากาศจริงตามค่าเริ่มต้นของ API
    return {
      rainMm: state.rain,
      visibilityM: state.visKm * 1000,
      temperatureC: state.temp,
      at: timestamp(),
    };
  }

  /* ---------- ดึงข้อมูลและวาดผล ---------- */

  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(refresh, DEBOUNCE_MS);
  }

  async function refresh() {
    if (!window.RiskAPI.isOnline) {
      renderOffline();
      return;
    }
    const map = window.MapView.instance;
    if (!map) return;

    state.loading = true;
    renderStats();

    const data = await window.RiskAPI.points(map.getBounds(), {
      limit: 500,
      minScore: state.active ? 0 : CFG.RISK_MIN_SCORE,
      ...params(),
    });

    state.loading = false;
    if (!data || !Array.isArray(data.points)) {
      renderOffline();
      return;
    }

    state.lastData = data;

    const shown = data.points.filter((p) => p.score >= state.minScore);
    window.MapView.setRiskPoints(state.active ? shown : data.points);

    if (state.active) {
      renderStats(shown);
      renderTop(shown);
    }
  }

  /* ---------- การแสดงผลในแผง ---------- */

  function renderStats(points) {
    const box = $('#fcStats');
    if (!box) return;

    if (state.loading) {
      box.innerHTML = '<div class="fc-loading">กำลังคำนวณ…</div>';
      return;
    }
    if (!points || !points.length) {
      box.innerHTML = '<div class="fc-loading">ไม่มีจุดเสี่ยงในกรอบนี้ — ลองเลื่อนแผนที่หรือลดเกณฑ์คะแนน</div>';
      return;
    }

    const scores = points.map((p) => p.score);
    const danger = scores.filter((s) => s >= 75).length;
    const avg = scores.reduce((a, b) => a + b, 0) / scores.length;
    const max = Math.max(...scores);

    box.innerHTML = `
      <div class="fc-stat"><span>จุดที่แสดง</span><strong>${points.length}</strong></div>
      <div class="fc-stat fc-stat--danger"><span>ระดับอันตราย</span><strong>${danger}</strong></div>
      <div class="fc-stat"><span>คะแนนเฉลี่ย</span><strong>${avg.toFixed(0)}</strong></div>
      <div class="fc-stat"><span>สูงสุด</span><strong>${max.toFixed(0)}</strong></div>`;
  }

  function renderTop(points) {
    const list = $('#fcTop');
    if (!list) return;

    const top = [...points].sort((a, b) => b.score - a.score).slice(0, 8);
    if (!top.length) {
      list.innerHTML = '';
      return;
    }

    list.innerHTML = top
      .map(
        (p) => `
        <li class="fc-item" data-id="${escapeHtml(p.point_id)}"
            data-lng="${p.lon}" data-lat="${p.lat}" style="--item-color:${p.color}">
          <span class="fc-item__score" style="background:${p.color}">${Math.round(p.score)}</span>
          <span class="fc-item__body">
            <strong>${escapeHtml(p.road_name || 'จุดเสี่ยง')}</strong>
            <em>${escapeHtml(p.province || '')} · ${escapeHtml(p.level_label)}</em>
          </span>
        </li>`
      )
      .join('');

    list.querySelectorAll('.fc-item').forEach((el) => {
      el.addEventListener('click', () => {
        const lng = parseFloat(el.dataset.lng);
        const lat = parseFloat(el.dataset.lat);
        window.MapView.instance.flyTo({ center: [lng, lat], zoom: 15, duration: 1000 });
        window.App.explainRiskPoint(el.dataset.id);
      });
    });
  }

  function renderOffline() {
    const stats = $('#fcStats');
    const list = $('#fcTop');
    if (stats) {
      stats.innerHTML = `
        <div class="fc-loading">
          ยังไม่ได้เชื่อมต่อโมเดล AI<br />
          เปิด backend ด้วยคำสั่ง <code>make api</code> แล้วรีเฟรชหน้านี้
        </div>`;
    }
    if (list) list.innerHTML = '';
  }

  /* ---------- ป้ายบอกค่าบน slider ---------- */

  function syncLabels() {
    $('#fcRainVal').textContent = `${state.rain.toFixed(1)} มม./ชม.`;
    $('#fcVisVal').textContent =
      state.visKm >= 1 ? `${state.visKm.toFixed(1)} กม.` : `${Math.round(state.visKm * 1000)} ม.`;
    $('#fcTempVal').textContent = `${state.temp.toFixed(0)}°C`;
    $('#fcHourVal').textContent = `${String(state.hour).padStart(2, '0')}:00 น.`;
    $('#fcScoreVal').textContent = `${state.minScore}+`;

    // บอกบริบทของเวลาที่เลือก ให้เข้าใจว่าทำไมคะแนนถึงขยับ
    const notes = [];
    if (state.hour >= 19 || state.hour <= 5) notes.push('กลางคืน');
    if ((state.hour >= 7 && state.hour <= 9) || (state.hour >= 16 && state.hour <= 19))
      notes.push('ชั่วโมงเร่งด่วน');
    if (state.holiday) notes.push('ช่วง 7 วันอันตราย');
    if (state.rain > 0.1) notes.push('ฝนตก');
    if (state.visKm < 2) notes.push('ทัศนวิสัยต่ำ');

    $('#fcContext').textContent = notes.length
      ? `ปัจจัยที่กำลังจำลอง: ${notes.join(' · ')}`
      : 'สภาพปกติ ไม่มีปัจจัยเสี่ยงพิเศษ';
  }

  function markActivePreset(name) {
    document.querySelectorAll('#fcPresets .fc-preset').forEach((b) => {
      b.classList.toggle('is-active', b.dataset.preset === name);
    });
  }

  /* ---------- การผูกเหตุการณ์ ---------- */

  function buildPresets() {
    const box = $('#fcPresets');
    box.innerHTML = Object.keys(PRESETS)
      .map((name) => `<button type="button" class="fc-preset" data-preset="${name}">${name}</button>`)
      .join('');

    box.querySelectorAll('.fc-preset').forEach((btn) => {
      btn.addEventListener('click', () => {
        const p = PRESETS[btn.dataset.preset];
        state.rain = p.rain;
        state.visKm = p.visKm;
        state.temp = p.temp;
        $('#fcRain').value = p.rain;
        $('#fcVis').value = p.visKm;
        $('#fcTemp').value = p.temp;
        markActivePreset(btn.dataset.preset);
        syncLabels();
        schedule();
      });
    });
  }

  function bindSlider(id, key, transform) {
    const el = $(id);
    el.addEventListener('input', () => {
      state[key] = transform ? transform(el.value) : parseFloat(el.value);
      markActivePreset(null);   // แก้เองแล้วไม่ใช่สถานการณ์สำเร็จรูปอีกต่อไป
      syncLabels();
      schedule();
    });
  }

  function init() {
    buildPresets();

    $('#fcRain').value = state.rain;
    $('#fcVis').value = state.visKm;
    $('#fcTemp').value = state.temp;
    $('#fcHour').value = state.hour;
    $('#fcScore').value = state.minScore;

    bindSlider('#fcRain', 'rain');
    bindSlider('#fcVis', 'visKm');
    bindSlider('#fcTemp', 'temp');
    bindSlider('#fcHour', 'hour', (v) => parseInt(v, 10));
    bindSlider('#fcScore', 'minScore', (v) => parseInt(v, 10));

    $('#fcHoliday').addEventListener('change', (e) => {
      state.holiday = e.target.checked;
      syncLabels();
      schedule();
    });

    $('#fcNow').addEventListener('click', () => {
      state.hour = new Date().getHours();
      state.rain = 0;
      state.visKm = 20;
      state.temp = 30;
      state.holiday = false;
      $('#fcHour').value = state.hour;
      $('#fcRain').value = 0;
      $('#fcVis').value = 20;
      $('#fcTemp').value = 30;
      $('#fcHoliday').checked = false;
      markActivePreset(null);
      syncLabels();
      schedule();
    });

    syncLabels();
  }

  /** เปิด/ปิดโหมดจุดเสี่ยง */
  function setActive(on) {
    state.active = on;
    if (on) {
      syncLabels();
      refresh();
    }
  }

  /** จุดเสี่ยงชุดล่าสุดที่ดึงมา — แท็บคุณภาพโมเดลเอาไปทำตารางและ CSV ต่อ */
  function lastPoints() {
    return state.lastData ? state.lastData.points : [];
  }

  return {
    init,
    setActive,
    refresh,
    schedule,
    params,
    lastPoints,
    get isActive() { return state.active; },
  };
})();

/* แผง "จุดเสี่ยงข้างหน้า" — ตอบคำถามว่า อีกกี่เมตรจะถึงจุดที่มีความเสี่ยง
 *
 * ข้อมูลมาได้สองทาง
 *   1. จากโมเดล AI ผ่าน FastAPI (/risk/ahead) เมื่อ backend เปิดอยู่
 *   2. จากรายงานที่ผู้ใช้กรอกเองซึ่งเก็บในเครื่อง เมื่อไม่มี backend
 *
 * เรื่องระยะทาง: ดึงรายการจากเซิร์ฟเวอร์ทุก ๆ ไม่กี่วินาทีก็พอ แต่ตัวเลขเมตร
 * ต้องนับถอยหลังต่อเนื่อง จึงคำนวณระยะใหม่เองทุก 300 มิลลิวินาที
 * จากตำแหน่งรถที่กำลังแสดงอยู่จริงบนจอ ทำให้ตัวเลขตรงกับที่ตาเห็น
 */
window.HUD = (function () {
  const CFG = window.APP_CONFIG;
  const U = window.Utils;
  const { $, el, escapeHtml } = U;

  const REFRESH_MS = 300;          // ความถี่ในการอัปเดตตัวเลขระยะทาง
  const REFETCH_MS = 5000;         // ความถี่ในการขอรายการใหม่จากเซิร์ฟเวอร์
  const REFETCH_DISTANCE_M = 250;  // หรือเมื่อรถวิ่งไปไกลกว่านี้
  // มุมที่ถือว่า "อยู่ข้างหน้า" — ต้องตรงกับค่าเริ่มต้นใน utils/geo.py ฝั่ง backend
  // เพื่อให้ผลจากโมเดลกับผลที่คำนวณในเครื่องสอดคล้องกัน
  const AHEAD_CONE_DEG = 75;
  const MAX_ITEMS = 3;

  let timer = null;
  let cached = [];                 // จุดเสี่ยงที่ดึงมาล่าสุด
  let source = 'local';            // 'ai' หรือ 'local'
  let lastFetchAt = 0;
  let lastFetchPos = null;
  let fetching = false;

  function container() {
    return $('#riskAhead');
  }

  /* ---------- แหล่งข้อมูล ---------- */

  /** ดึงจากโมเดล AI
   *
   * ส่งสถานการณ์ที่แผงพยากรณ์กำลังจำลองไปด้วย ระยะเตือนที่รถเห็นจะได้ตรงกับ
   * สีของจุดบนแผนที่ ไม่ใช่คำนวณจากสภาพอากาศคนละชุด
   */
  async function fetchFromApi(pos, heading) {
    const data = await window.RiskAPI.ahead(pos[0], pos[1], heading, {
      radiusM: 4000,
      minScore: 40,
      limit: 6,
      ...window.Forecast.params(),
    });
    if (!data || !Array.isArray(data.points)) return null;

    return data.points.map((p) => ({
      id: p.point_id,
      lng: p.lon,
      lat: p.lat,
      title: p.road_name || 'จุดเสี่ยงจากโมเดล',
      subtitle: p.province || '',
      score: p.score,
      color: p.color,
      levelLabel: p.level_label,
      icon: '⚠️',
    }));
  }

  /** ถอยไปใช้รายงานที่ผู้ใช้กรอกเอง เมื่อไม่มี backend */
  function collectFromLocal() {
    return window.Store.visibleReports().map((r) => {
      const def = CFG.HAZARD_TYPES[r.type];
      const sev = CFG.SEVERITY[r.severity];
      return {
        id: r.id,
        lng: r.lng,
        lat: r.lat,
        title: def.label,
        subtitle: r.road || '',
        score: null,
        color: def.color,
        levelLabel: sev.label,
        icon: def.icon,
      };
    });
  }

  /* ---------- ลูปหลัก ---------- */

  function currentPosition() {
    // ใช้ตำแหน่งที่รถแสดงอยู่บนจอก่อน เพื่อให้ระยะตรงกับภาพที่เห็น
    return (window.Vehicle && window.Vehicle.position()) || window.Store.state.userPosition;
  }

  function currentHeading() {
    if (window.Vehicle && window.Vehicle.isMoving) return window.Vehicle.heading();
    return window.Store.state.userHeading;
  }

  async function maybeRefetch(pos, heading) {
    if (fetching) return;

    const now = Date.now();
    const movedFar =
      lastFetchPos && U.distance(lastFetchPos, pos) > REFETCH_DISTANCE_M;
    if (cached.length && !movedFar && now - lastFetchAt < REFETCH_MS) return;

    fetching = true;
    try {
      let items = null;
      if (window.RiskAPI.isOnline) {
        items = await fetchFromApi(pos, heading);
      }
      if (items) {
        cached = items;
        source = 'ai';
      } else {
        cached = collectFromLocal();
        source = 'local';
      }
      lastFetchAt = now;
      lastFetchPos = pos.slice();
    } finally {
      fetching = false;
    }
  }

  /** คำนวณระยะและกรองเอาเฉพาะจุดที่อยู่ข้างหน้า */
  function upcoming(pos, heading) {
    const list = [];
    for (const item of cached) {
      const distance = U.distance(pos, [item.lng, item.lat]);
      if (distance > 5000) continue;

      let ahead = true;
      if (typeof heading === 'number') {
        const brg = U.bearing(pos, [item.lng, item.lat]);
        ahead = Math.abs(((brg - heading + 540) % 360) - 180) <= AHEAD_CONE_DEG;
      }
      if (!ahead) continue;

      list.push({ ...item, distance });
    }
    list.sort((a, b) => a.distance - b.distance);
    return list.slice(0, MAX_ITEMS);
  }

  function tick() {
    const box = container();
    if (!box) return;

    const pos = currentPosition();
    if (!pos) {
      renderIdle(box);
      return;
    }

    const heading = currentHeading();
    maybeRefetch(pos, heading);
    render(box, upcoming(pos, heading));
  }

  /* ---------- การแสดงผล ---------- */

  function renderIdle(box) {
    box.hidden = false;
    box.innerHTML = `
      <div class="hud__head">
        <span class="hud__title">จุดเสี่ยงข้างหน้า</span>
      </div>
      <div class="hud__idle">
        เริ่มติดตามตำแหน่ง หรือกด 🚙 จำลองการขับ<br />เพื่อดูจุดเสี่ยงบนเส้นทาง
      </div>`;
  }

  function render(box, items) {
    box.hidden = false;

    const badge =
      source === 'ai'
        ? '<span class="hud__badge hud__badge--ai">โมเดล AI</span>'
        : '<span class="hud__badge">ข้อมูลในเครื่อง</span>';

    if (!items.length) {
      box.innerHTML = `
        <div class="hud__head">
          <span class="hud__title">จุดเสี่ยงข้างหน้า</span>${badge}
        </div>
        <div class="hud__clear">✅ เส้นทางข้างหน้าปลอดโปร่ง</div>`;
      return;
    }

    const rows = items
      .map((item) => {
        const meters =
          item.distance < 1000
            ? `${Math.round(item.distance / 10) * 10} ม.`
            : `${(item.distance / 1000).toFixed(1)} กม.`;

        // แถบความคืบหน้า: ยิ่งใกล้ยิ่งเต็ม ให้รู้สึกถึงระยะที่ลดลง
        const closeness = Math.max(0, Math.min(1, 1 - item.distance / 3000));
        const score =
          item.score != null
            ? `<span class="hud__score" style="--score-color:${item.color}">${Math.round(item.score)}</span>`
            : '';

        return `
          <li class="hud__item" style="--item-color:${item.color}">
            <div class="hud__icon">${item.icon}</div>
            <div class="hud__body">
              <div class="hud__row">
                <strong>${escapeHtml(item.title)}</strong>${score}
              </div>
              <div class="hud__sub">${escapeHtml(item.subtitle || item.levelLabel || '')}</div>
              <div class="hud__bar"><i style="width:${(closeness * 100).toFixed(0)}%"></i></div>
            </div>
            <div class="hud__distance">
              <span class="hud__meters">${meters}</span>
              <span class="hud__label">ข้างหน้า</span>
            </div>
          </li>`;
      })
      .join('');

    box.innerHTML = `
      <div class="hud__head">
        <span class="hud__title">จุดเสี่ยงข้างหน้า</span>${badge}
      </div>
      <ul class="hud__list">${rows}</ul>`;
  }

  /* ---------- วงจรชีวิต ---------- */

  function start() {
    if (timer) return;
    tick();
    timer = setInterval(tick, REFRESH_MS);
  }

  function stop() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  /** บังคับให้ดึงข้อมูลใหม่รอบหน้า (เรียกเมื่อผู้ใช้เพิ่ม/ลบรายงาน) */
  function invalidate() {
    lastFetchAt = 0;
    lastFetchPos = null;
  }

  return { start, stop, invalidate, get source() { return source; } };
})();

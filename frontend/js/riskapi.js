/* คุยกับ FastAPI ที่คำนวณคะแนนความเสี่ยงจากโมเดล AI
 *
 * หลักการสำคัญ: เว็บต้องใช้งานได้แม้ backend ไม่ได้เปิด
 * ทุกฟังก์ชันจึงคืน null เมื่อเรียกไม่สำเร็จ แล้วให้ผู้เรียกตัดสินใจว่าจะทำอย่างไรต่อ
 * (ปกติคือถอยไปใช้รายงานที่ผู้ใช้กรอกเองซึ่งเก็บอยู่ในเครื่อง)
 */
window.RiskAPI = (function () {
  const CFG = window.APP_CONFIG;

  let online = false;
  let checked = false;
  let info = null;
  let base = CFG.API_CANDIDATES[0] || '';   // ที่อยู่ API ที่ใช้อยู่จริง

  const TIMEOUT_MS = 6000;

  async function request(path, params, origin) {
    const url = new URL((origin ?? base) + path);
    if (params) {
      for (const [key, value] of Object.entries(params)) {
        if (value !== undefined && value !== null) url.searchParams.set(key, value);
      }
    }

    // ตัดการรอเมื่อ backend ไม่ตอบ ไม่งั้นหน้าเว็บจะค้างรอไปเรื่อย
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);

    try {
      const res = await fetch(url, { signal: controller.signal });
      if (!res.ok) {
        // 503 = เซิร์ฟเวอร์เปิดอยู่แต่ยังไม่ได้เทรนโมเดล ถือว่าใช้งานไม่ได้เช่นกัน
        if (res.status === 503) online = false;
        return null;
      }
      online = true;
      return await res.json();
    } catch (_) {
      online = false;
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  /** ตรวจว่า backend พร้อมใช้งานไหม เรียกครั้งเดียวตอนเปิดเว็บ
   *
   * ไล่ลองที่อยู่ที่เป็นไปได้ทีละอัน อันแรกที่ตอบว่าโหลดโมเดลแล้วคือตัวที่จะใช้ต่อไป
   */
  async function checkHealth() {
    checked = true;

    for (const origin of CFG.API_CANDIDATES) {
      const data = await request('/health', null, origin);
      if (data && data.model_loaded) {
        base = origin;
        info = data;
        online = true;
        return true;
      }
      // ตอบแต่ยังไม่ได้เทรนโมเดล ก็จำที่อยู่ไว้เพื่อรายงานสาเหตุให้ถูก
      if (data) {
        base = origin;
        info = data;
      }
    }

    online = false;
    return false;
  }

  /** จุดเสี่ยงในกรอบแผนที่ที่กำลังมองอยู่ */
  async function points(bounds, opts = {}) {
    if (!online) return null;
    const bbox = [
      bounds.getWest().toFixed(5),
      bounds.getSouth().toFixed(5),
      bounds.getEast().toFixed(5),
      bounds.getNorth().toFixed(5),
    ].join(',');

    return request('/risk/points', {
      bbox,
      limit: opts.limit || 400,
      min_score: opts.minScore ?? 25,
      rain_mm: opts.rainMm,
      visibility_m: opts.visibilityM,
      temperature_c: opts.temperatureC,
      at: opts.at,
    });
  }

  /** จุดเสี่ยงข้างหน้ารถ พร้อมระยะทางเป็นเมตร — ตัวที่ป้อนแผง HUD */
  async function ahead(lng, lat, heading, opts = {}) {
    if (!online) return null;
    return request('/risk/ahead', {
      lat: lat.toFixed(6),
      lon: lng.toFixed(6),
      heading: typeof heading === 'number' ? heading.toFixed(1) : undefined,
      radius_m: opts.radiusM || 4000,
      min_score: opts.minScore ?? 40,
      limit: opts.limit || 4,
      rain_mm: opts.rainMm,
      visibility_m: opts.visibilityM,
      temperature_c: opts.temperatureC,
      at: opts.at,
    });
  }

  /** เหตุผลว่าทำไมจุดนั้นเสี่ยง (มาจาก SHAP)
   *
   * ส่งสถานการณ์ที่กำลังจำลองไปด้วย เพื่อให้เหตุผลตรงกับคะแนนที่เห็นบนแผนที่
   * ไม่ใช่คำนวณจากสภาพอากาศคนละชุด
   */
  async function explain(pointId, opts = {}) {
    if (!online) return null;
    return request('/risk/explain/' + encodeURIComponent(pointId), {
      rain_mm: opts.rainMm,
      visibility_m: opts.visibilityM,
      temperature_c: opts.temperatureC,
      at: opts.at,
    });
  }

  /** ผลการวัดคุณภาพโมเดลทั้งหมด (ใช้ในแท็บคุณภาพโมเดล) */
  async function metrics() {
    if (!online) return null;
    return request('/metrics');
  }

  return {
    checkHealth,
    points,
    ahead,
    explain,
    metrics,
    get isOnline() { return online; },
    get wasChecked() { return checked; },
    get info() { return info; },
    get baseUrl() { return base; },
  };
})();

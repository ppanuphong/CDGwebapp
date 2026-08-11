/* ไอคอนรถที่วิ่งอยู่บนถนน
 *
 * ปัญหาที่ไฟล์นี้แก้: ตำแหน่งเข้ามาเป็นช่วง ๆ (GPS ทุก 1-3 วินาที
 * โหมดจำลองทุก 0.4 วินาที) ถ้าย้ายหมุดไปตรง ๆ ตามที่ได้รับ รถจะกระโดดทีละก้าว
 * ไฟล์นี้จึงเก็บ "ตำแหน่งเป้าหมาย" ไว้ แล้วค่อย ๆ เลื่อนรถเข้าหาเป้าหมายทุกเฟรม
 * ผลคือรถวิ่งลื่นไหลเหมือนแอปนำทางจริง
 */
window.Vehicle = (function () {
  const U = window.Utils;

  let map = null;
  let marker = null;
  let frame = null;

  // ตำแหน่งที่วาดอยู่จริงบนจอ กับตำแหน่งที่ได้รับมาล่าสุด
  let current = null;   // [lng, lat]
  let target = null;    // [lng, lat]
  let currentHeading = 0;
  let targetHeading = 0;
  let moving = false;
  let lastUpdate = 0;

  // ความเร็วในการไล่ตามเป้าหมาย (0-1 ต่อเฟรม) ยิ่งมากยิ่งตามไว แต่กระตุกง่าย
  const POSITION_EASE = 0.12;
  const HEADING_EASE = 0.16;

  /** SVG รถมองจากด้านบน หัวรถชี้ไปทาง "บน" ของภาพ (ตรงกับ bearing 0) */
  function carSvg() {
    return `
      <svg viewBox="0 0 44 76" width="44" height="76" aria-hidden="true">
        <defs>
          <linearGradient id="carBody" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#5ac8fa"/>
            <stop offset="55%" stop-color="#0a84ff"/>
            <stop offset="100%" stop-color="#0040dd"/>
          </linearGradient>
        </defs>
        <rect x="6" y="4" width="32" height="68" rx="13" fill="url(#carBody)"
              stroke="rgba(255,255,255,0.95)" stroke-width="2.5"/>
        <path d="M12 22 Q22 14 32 22 L30 32 Q22 28 14 32 Z" fill="rgba(255,255,255,0.85)"/>
        <rect x="13" y="46" width="18" height="12" rx="4" fill="rgba(255,255,255,0.35)"/>
        <circle cx="14" cy="10" r="2.6" fill="#fffbe6"/>
        <circle cx="30" cy="10" r="2.6" fill="#fffbe6"/>
      </svg>`;
  }

  function build() {
    const wrap = U.el('div', 'vehicle-marker');
    wrap.innerHTML = `
      <div class="vehicle-marker__beam"></div>
      <div class="vehicle-marker__shadow"></div>
      <div class="vehicle-marker__car">${carSvg()}</div>`;
    return wrap;
  }

  function attach(mapInstance) {
    map = mapInstance;
  }

  function ensureMarker() {
    if (marker || !map || !current) return;
    marker = new maplibregl.Marker({
      element: build(),
      // ให้รถ "นอนราบไปกับถนน" และหมุนตามแผนที่ เหมือนรถจริงในมุมมอง 3 มิติ
      pitchAlignment: 'map',
      rotationAlignment: 'map',
    })
      .setLngLat(current)
      .addTo(map);
  }

  /** รับตำแหน่งใหม่จาก GPS หรือโหมดจำลอง */
  function update(coord, heading) {
    if (!coord) return;
    target = coord;
    lastUpdate = performance.now();

    if (typeof heading === 'number' && !Number.isNaN(heading)) {
      targetHeading = heading;
    } else if (current) {
      // ไม่มีค่าทิศจากอุปกรณ์ ให้เดาจากทิศที่กำลังเคลื่อนที่ไป
      const moved = U.distance(current, coord);
      if (moved > 3) targetHeading = U.bearing(current, coord);
    }

    if (!current) {
      current = coord.slice();
      currentHeading = targetHeading;
      ensureMarker();
    }

    setMoving(true);
    start();
  }

  function setMoving(on) {
    if (moving === on) return;
    moving = on;
    if (marker) marker.getElement().classList.toggle('is-moving', on);
  }

  /** ลูปวาดภาพ: ขยับรถเข้าหาเป้าหมายทีละนิดทุกเฟรม */
  function tick() {
    frame = requestAnimationFrame(tick);
    if (!marker || !current || !target) return;

    const dLng = target[0] - current[0];
    const dLat = target[1] - current[1];

    // ใกล้พอแล้วก็หยุดขยับ ไม่งั้นจะสั่นอยู่กับที่ตลอดเวลา
    if (Math.abs(dLng) < 1e-7 && Math.abs(dLat) < 1e-7) {
      // ไม่ได้รับตำแหน่งใหม่มานานกว่า 3 วินาที ถือว่ารถจอด
      if (performance.now() - lastUpdate > 3000) setMoving(false);
    } else {
      current = [current[0] + dLng * POSITION_EASE, current[1] + dLat * POSITION_EASE];
      marker.setLngLat(current);
    }

    // หมุนหัวรถตามทิศ โดยเลือกทางที่หมุนสั้นที่สุด (ไม่หมุนอ้อมโลก)
    let diff = ((targetHeading - currentHeading + 540) % 360) - 180;
    if (Math.abs(diff) > 0.3) {
      currentHeading = (currentHeading + diff * HEADING_EASE + 360) % 360;
      marker.setRotation(currentHeading);
    }
  }

  function start() {
    if (frame == null) frame = requestAnimationFrame(tick);
  }

  function stop() {
    if (frame != null) {
      cancelAnimationFrame(frame);
      frame = null;
    }
  }

  /** ตำแหน่งที่รถแสดงอยู่จริงบนจอ (ใช้คำนวณระยะให้ตรงกับที่ตาเห็น) */
  function position() {
    return current;
  }

  function heading() {
    return currentHeading;
  }

  function reset() {
    stop();
    if (marker) {
      marker.remove();
      marker = null;
    }
    current = null;
    target = null;
  }

  return { attach, update, position, heading, reset, stop, start,
           get isMoving() { return moving; } };
})();

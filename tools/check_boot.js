/* ตรวจว่าหน้าเว็บเริ่มระบบได้ครบและปุ่มใช้งานได้จริง โดยไม่ต้องเปิดเบราว์เซอร์
 *
 * ทำไมต้องมี: บั๊กที่เจ็บที่สุดของหน้าเว็บนี้คือ "หน้าตาปกติทุกอย่าง แต่กดอะไรไม่ได้เลย"
 * ซึ่ง syntax checker จับไม่ได้ เพราะไฟล์ถูกต้องหมด ปัญหาอยู่ที่ตอนรันจริง
 * เช่นขั้นตอนหนึ่งของการเริ่มระบบพัง แล้วขั้นที่เหลือ (รวมถึงการผูก event ให้ปุ่ม)
 * ไม่ได้ทำงานต่อ
 *
 * สคริปต์นี้โหลด index.html เข้า jsdom รันสคริปต์ทั้งหมดจริง ๆ แล้วลองกดปุ่ม
 * ทดสอบสองสถานการณ์
 *   1. ทุกอย่างปกติ
 *   2. MapLibre โหลดไม่ได้ (เน็ตมีปัญหา หรือเบราว์เซอร์ไม่รองรับ WebGL)
 * ทั้งสองกรณีปุ่มต้องใช้งานได้ และกรณีที่สองต้องมีข้อความบอกผู้ใช้ด้วย
 *
 * วิธีใช้:  node tools/check_boot.js
 * ต้องมี jsdom:  npm install jsdom
 */
const fs = require('fs');
const path = require('path');
const { JSDOM, VirtualConsole } = require('jsdom');

const FRONTEND = path.join(__dirname, '..', 'frontend');

// ปุ่มหลักที่ต้องกดได้เสมอไม่ว่าอะไรจะพัง
const REQUIRED_BUTTONS = [
  'btnTrack', 'btnSim', 'btnSettings', 'filterAll', 'btnReset', 'fcNow', 'miCsv',
];

function loadPage({ breakMap }) {
  const virtualConsole = new VirtualConsole();

  // ตัดทรัพยากรภายนอกออก เราจะใส่ตัวปลอมเอง
  const html = fs
    .readFileSync(path.join(FRONTEND, 'index.html'), 'utf8')
    .replace(/<script src="https:\/\/[^"]*"><\/script>/g, '')
    .replace(/<link[^>]*maplibre[^>]*>/g, '');

  const dom = new JSDOM(html, {
    runScripts: 'dangerously',
    url: 'http://127.0.0.1:8123/',
    virtualConsole,
    pretendToBeVisual: true,
  });
  const w = dom.window;

  if (breakMap) {
    w.maplibregl = undefined;
  } else {
    class FakeMarker {
      setLngLat() { return this; }
      addTo() { return this; }
      remove() {}
      setRotation() {}
      getElement() { return w.document.createElement('div'); }
    }
    const fakeMap = new Proxy({}, {
      get(_t, p) {
        if (p === 'on' || p === 'once') {
          return (ev, a, b) => {
            const cb = typeof a === 'function' ? a : b;
            if (ev === 'load' && cb) setTimeout(cb, 0);
          };
        }
        if (p === 'getCanvas') return () => ({ style: {} });
        if (p === 'getCenter') return () => ({ lng: 100.5, lat: 13.7 });
        if (p === 'getBounds') return () => ({
          getWest: () => 100.3, getSouth: () => 13.5,
          getEast: () => 100.9, getNorth: () => 14.0,
        });
        if (p === 'getZoom') return () => 12;
        if (p === 'isStyleLoaded') return () => true;
        if (p === 'getSource' || p === 'getLayer') return () => null;
        return () => {};
      },
    });
    w.maplibregl = {
      Map: function () { return fakeMap; },
      Marker: FakeMarker,
      NavigationControl: function () {},
    };
  }

  // ไม่ต่อ backend จริงระหว่างทดสอบ
  w.fetch = () => Promise.resolve({ ok: false, status: 503, json: () => Promise.resolve({}) });
  w.requestAnimationFrame = (cb) => setTimeout(() => cb(Date.now()), 16);
  w.cancelAnimationFrame = (id) => clearTimeout(id);

  for (const src of [...html.matchAll(/<script src="(js\/[^"]+)"/g)].map((m) => m[1])) {
    const el = w.document.createElement('script');
    el.textContent = fs.readFileSync(path.join(FRONTEND, src), 'utf8');
    w.document.body.appendChild(el);
  }
  w.document.dispatchEvent(new w.Event('DOMContentLoaded', { bubbles: true }));

  return w;
}

/** กดปุ่มจริงแล้วดูว่ามี handler ตอบสนองไหม */
function isClickable(w, id) {
  const el = w.document.getElementById(id);
  if (!el) return false;
  let fired = false;
  el.addEventListener('click', () => { fired = true; }, { capture: true });
  el.dispatchEvent(new w.MouseEvent('click', { bubbles: true, cancelable: true }));
  return fired;
}

function inspect(w) {
  const dead = REQUIRED_BUTTONS.filter((id) => !isClickable(w, id));

  // สลับแท็บต้องเปลี่ยนแผงได้จริง
  const modeButtons = [...w.document.querySelectorAll('#modeSwitch button')];
  let modeSwitchWorks = false;
  if (modeButtons.length > 1) {
    modeButtons[1].dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    modeSwitchWorks = w.document.getElementById('panelForecast').hidden === false;
  }

  // กล่องแจ้งข้อผิดพลาดมีอยู่ใน HTML เสมอ จึงต้องดูว่าถูกซ่อนอยู่ไหม ไม่ใช่ดูว่ามีไหม
  const errorBox = w.document.getElementById('bootError');
  const errorShown = !!errorBox && !errorBox.hidden;
  return {
    dead,
    modeSwitchWorks,
    errorShown,
    errorText: errorShown ? errorBox.querySelector('ul').textContent.trim() : '',
  };
}

async function scenario(label, options, expectError) {
  const w = loadPage(options);
  await new Promise((r) => setTimeout(r, 800));
  const result = inspect(w);

  const problems = [];
  if (result.dead.length) problems.push(`ปุ่มที่กดไม่ได้: ${result.dead.join(', ')}`);
  if (!result.modeSwitchWorks) problems.push('สลับแท็บไม่ทำงาน');
  if (expectError && !result.errorShown) {
    problems.push('ควรแสดงข้อความแจ้งผู้ใช้เมื่อเริ่มระบบไม่สำเร็จ แต่ไม่มี');
  }
  if (!expectError && result.errorShown) {
    problems.push(`มีข้อผิดพลาดที่ไม่ควรเกิด: ${result.errorText}`);
  }

  console.log(`${problems.length ? 'ไม่ผ่าน' : 'ผ่าน  '}  ${label}`);
  problems.forEach((p) => console.log(`         - ${p}`));
  return problems.length === 0;
}

(async () => {
  const ok = [
    await scenario('ทุกอย่างปกติ — ปุ่มต้องใช้ได้ทั้งหมด', { breakMap: false }, false),
    await scenario('MapLibre โหลดไม่ได้ — ปุ่มอื่นต้องยังใช้ได้และต้องแจ้งผู้ใช้', { breakMap: true }, true),
  ];
  process.exit(ok.every(Boolean) ? 0 : 1);
})();
